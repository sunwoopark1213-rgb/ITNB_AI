import os

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import (
    AuditLog,
    Customer,
    Document,
    Email,
    Event,
    Project,
    Task,
    User,
    UserSession,
)
from app.security import hash_password

PASSWORD = "test-only-password-123"
MODELS = (
    Email, Event, Task, Project, Document, Customer, AuditLog, UserSession, User
)


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("MAIL_PROVIDER", "demo")
    with Session(engine) as db:
        for model in MODELS:
            db.execute(delete(model))
        db.commit()


def logged_in_client(role="staff"):
    email = f"{role}@test.example"
    with Session(engine) as db:
        db.add(
            User(
                email=email,
                name="테스트",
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
    return client


def ask(client, question):
    response = client.post("/api/chat", json={"question": question})
    assert response.status_code == 200
    return response.json()["text"]


def test_overdue():
    client = logged_in_client()
    client.post("/api/tasks", json={"title": "늦은 일", "due_date": "2000-01-01"})
    assert "늦은 일" in ask(client, "지연 업무 알려줘")


def test_customer_search():
    client = logged_in_client()
    client.post("/api/customers", json={"name": "DEMO상사", "contact_name": "담당"})
    assert "담당자: 담당" in ask(client, "DEMO상사 정보")


def test_unknown_question():
    assert "이렇게 물어보세요" in ask(logged_in_client(), "날씨 어때")


def test_other_users_mail_hidden():
    with Session(engine) as db:
        owner = User(
            email="owner@test.example", name="o", role="staff", password_hash="x"
        )
        db.add(owner)
        db.flush()
        db.add(
            Email(
                owner_id=owner.id, source="demo", uid="1", sender_name="",
                sender_address="", subject="비밀 메일", body="",
                attachment_names=[], category="other", needs_reply=True,
            )
        )
        db.commit()
    assert "비밀 메일" not in ask(logged_in_client(), "미회신 메일")


def test_weekly_report():
    text = logged_in_client().get("/api/reports/weekly").json()["text"]
    assert "주간 업무 보고" in text
    assert "지연 업무 (0건)" in text