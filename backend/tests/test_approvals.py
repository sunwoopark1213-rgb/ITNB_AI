import os

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import Approval, AuditLog, Customer, Document, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"
MODELS = (Approval, Document, Customer, AuditLog, UserSession, User)


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("SLACK_ENABLED", "false")
    with Session(engine) as db:
        for model in MODELS:
            db.execute(delete(model))
        db.commit()


def login(name, role):
    email = f"{name}@test.example"
    with Session(engine) as db:
        db.add(
            User(
                email=email,
                name=name,
                role=role,
                password_hash=hash_password(PASSWORD),
            )
        )
        db.commit()
    client = TestClient(app)
    response = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200
    return client, response.json()["id"]


def request_approval(client, approver_id, **extra):
    data = {"title": "T", "content": "C", "approver_id": approver_id, **extra}
    return client.post("/api/approvals", json=data)


@pytest.fixture
def pair():
    staff, _ = login("staff", "staff")
    boss, boss_id = login("boss", "executive")
    return staff, boss, boss_id


def test_approve_once(pair):
    staff, boss, boss_id = pair
    url = f"/api/approvals/{request_approval(staff, boss_id).json()['id']}"
    result = boss.post(f"{url}/approve", json={}).json()
    assert result["status"] == "approved"
    assert [e["action"] for e in result["events"]] == ["request", "approve"]
    assert boss.post(f"{url}/approve", json={}).status_code == 409


def test_self_approval_rejected(pair):
    _, boss, boss_id = pair
    assert request_approval(boss, boss_id).status_code == 422


def test_only_assigned_approver(pair):
    staff, _, boss_id = pair
    admin, _ = login("admin", "admin")
    url = f"/api/approvals/{request_approval(staff, boss_id).json()['id']}"
    assert staff.post(f"{url}/approve", json={}).status_code == 403
    assert admin.post(f"{url}/approve", json={}).status_code == 403


def test_reject_needs_comment(pair):
    staff, boss, boss_id = pair
    url = f"/api/approvals/{request_approval(staff, boss_id).json()['id']}"
    assert boss.post(f"{url}/reject", json={}).status_code == 422
    response = boss.post(f"{url}/reject", json={"comment": "사유"})
    assert response.json()["status"] == "rejected"


def test_hidden_from_others(pair):
    staff, _, boss_id = pair
    other, _ = login("other", "staff")
    url = f"/api/approvals/{request_approval(staff, boss_id).json()['id']}"
    assert other.get(url).status_code == 404
    assert other.get("/api/approvals").json() == []


def test_changed_document(pair):
    staff, boss, boss_id = pair
    customer = staff.post("/api/customers", json={"name": "DEMO"}).json()
    data = {
        "kind": "quote",
        "customer_id": customer["id"],
        "issue_date": "2026-12-15",
        "items": [{"name": "A", "quantity": 1, "unit_price": 100}],
    }
    document = staff.post("/api/documents", json=data).json()
    approval = request_approval(staff, boss_id, document_id=document["id"]).json()
    data["items"][0]["unit_price"] = 200
    staff.put(f"/api/documents/{document['id']}", json=data)
    response = boss.post(f"/api/approvals/{approval['id']}/approve", json={})
    assert response.status_code == 409