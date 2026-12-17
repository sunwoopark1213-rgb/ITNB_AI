import os
from uuid import uuid4

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import (
    Attachment, AuditLog, Customer, Delivery, Document, User, UserSession,
)
from app.security import hash_password

PASSWORD = "test-only-password-123"
PAST = "2000-01-01"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("SLACK_ENABLED", "false")
    with Session(engine) as db:
        for model in (Delivery, Attachment, Document, Customer, AuditLog, UserSession, User):
            db.execute(delete(model))
        db.commit()


def login(role="executive"):
    email = f"{role}@test.example"
    with Session(engine) as db:
        db.add(User(email=email, name=role, role=role, password_hash=hash_password(PASSWORD)))
        db.commit()
    client = TestClient(app)
    assert client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    ).status_code == 200
    return client


def create(client, **extra):
    data = {"title": "DEMO 납품", "scheduled_date": PAST, **extra}
    response = client.post("/api/deliveries", json=data)
    assert response.status_code == 201
    return response.json()


def add_file(category="inspection"):
    with Session(engine) as db:
        attachment = Attachment(
            category=category, filename="a.pdf", stored_name=uuid4().hex,
            content_type="application/pdf", size=1,
        )
        db.add(attachment)
        db.commit()
        return attachment.id


def delivery_document(client, kind="delivery", issue=True):
    customer = client.post("/api/customers", json={"name": "DEMO"}).json()
    document = client.post(
        "/api/documents",
        json={
            "kind": kind,
            "customer_id": customer["id"],
            "issue_date": "2026-12-15",
            "items": [{"name": "A", "quantity": 1, "unit_price": 100}],
        },
    ).json()
    if issue:
        client.post(f"/api/documents/{document['id']}/issue")
    return document["id"]


def messages(client, delivery_id):
    result = client.get(f"/api/checks/deliveries/{delivery_id}").json()
    return result, [item["message"] for item in result["issues"]]


def test_delayed_flag_and_filter():
    client = login()
    delivery = create(client)
    assert delivery["is_delayed"] is True
    assert len(client.get("/api/deliveries", params={"delayed": "true"}).json()) == 1
    future = create(client, scheduled_date="2999-01-01")
    assert future["is_delayed"] is False


def test_deliver_rules():
    client = login("staff")
    delivery = create(client)
    url = f"/api/deliveries/{delivery['id']}"
    assert client.post(f"{url}/deliver", json={"delivered_date": "2999-01-01"}).status_code == 422
    inspect = {"status": "in_progress"}
    assert client.post(f"{url}/inspection", json=inspect).status_code == 409
    assert client.post(f"{url}/deliver", json={"delivered_date": PAST}).status_code == 200
    assert client.post(f"{url}/deliver", json={"delivered_date": PAST}).status_code == 409


def test_inspection_flow():
    client = login()
    delivery = create(client)
    url = f"/api/deliveries/{delivery['id']}"
    client.post(f"{url}/deliver", json={"delivered_date": PAST})
    assert client.post(f"{url}/inspection", json={"status": "passed"}).status_code == 422
    passed = client.post(
        f"{url}/inspection", json={"status": "passed", "inspection_date": PAST}
    )
    assert passed.status_code == 200
    assert client.post(f"{url}/inspection", json={"status": "failed", "inspection_date": PAST}).status_code == 409


def test_link_rules():
    client = login()
    quote_id = delivery_document(client, kind="quote", issue=False)
    bad_document = {"title": "T", "scheduled_date": PAST, "document_id": quote_id}
    assert client.post("/api/deliveries", json=bad_document).status_code == 422
    bad_file = {"title": "T", "scheduled_date": PAST, "inspection_file_id": add_file("other")}
    assert client.post("/api/deliveries", json=bad_file).status_code == 422


def test_missing_documents_are_reported():
    client = login()
    delivery = create(client)
    url = f"/api/deliveries/{delivery['id']}"
    client.post(f"{url}/deliver", json={"delivered_date": PAST})
    client.post(f"{url}/inspection", json={"status": "passed", "inspection_date": PAST})
    result, texts = messages(client, delivery["id"])
    assert result["ok"] is False
    assert any("납품서" in text and "누락" in text for text in texts)
    assert any("검수확인서" in text and "누락" in text for text in texts)


def test_complete_delivery_is_ok():
    client = login()
    delivery = create(
        client, document_id=delivery_document(client), inspection_file_id=add_file()
    )
    url = f"/api/deliveries/{delivery['id']}"
    client.post(f"{url}/deliver", json={"delivered_date": PAST})
    client.post(f"{url}/inspection", json={"status": "passed", "inspection_date": PAST})
    result, _ = messages(client, delivery["id"])
    assert result == {"ok": True, "issues": []}


def test_cancel_is_manager_only():
    staff = login("staff")
    boss = login("executive")
    delivery = create(staff)
    url = f"/api/deliveries/{delivery['id']}"
    assert staff.post(f"{url}/cancel").status_code == 403
    assert boss.post(f"{url}/cancel").status_code == 200
    assert boss.post(f"{url}/deliver", json={"delivered_date": PAST}).status_code == 409



def test_dashboard_and_briefing():
    client = login()
    create(client)
    create(client, scheduled_date="2999-01-01")
    data = client.get("/api/dashboard").json()
    assert data["delayed_deliveries"] == 1
    assert data["upcoming_deliveries"] == 0
    text = client.get("/api/briefing").json()["text"]
    assert "납품 지연: 1건" in text


def test_chatbot_lists_delayed_delivery():
    client = login()
    create(client, title="늦은 납품")
    answer = client.post("/api/chat", json={"question": "납품 현황"}).json()["text"]
    assert "늦은 납품" in answer


def test_pre_delivery_notice_is_info_only():
    client = login()
    delivery = create(client, scheduled_date="2999-01-01")
    result, texts = messages(client, delivery["id"])
    assert result["ok"] is True
    assert {item["level"] for item in result["issues"]} == {"info"}
    assert any("납품서" in text and "검수확인서" in text for text in texts)