import os

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import ai, files
from app.db import engine
from app.main import app
from app.models import AuditLog, Email, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"


@pytest.fixture
def client(monkeypatch, tmp_path):
    monkeypatch.setenv("MAIL_PROVIDER", "demo")
    monkeypatch.setenv("AI_PROVIDER", "mock")
    monkeypatch.setattr(files, "FILES_DIR", tmp_path)
    with Session(engine) as db:
        for model in (Email, AuditLog, UserSession, User):
            db.execute(delete(model))
        db.add(
            User(
                email="staff@test.example",
                name="테스트",
                role="staff",
                password_hash=hash_password(PASSWORD),
            )
        )
        db.commit()
    test_client = TestClient(app)
    test_client.post(
        "/api/auth/login",
        json={"email": "staff@test.example", "password": PASSWORD},
    )
    assert test_client.post("/api/emails/sync").status_code == 200
    return test_client


def mail_url(client, keyword):
    mails = client.get("/api/emails").json()
    mail = next(m for m in mails if keyword in m["subject"])
    return f"/api/emails/{mail['id']}"


def test_analyze_does_not_change_mail(client):
    url = mail_url(client, "견적")
    assert client.post(f"{url}/analyze").json()["category"] == "quote"
    assert client.get(url).json()["category"] == "other"


def test_suspicious(client):
    result = client.post(f"{mail_url(client, '인젝션')}/analyze").json()
    assert result["suspicious"] is True
    assert result["needs_reply"] is False


def test_draft_saved_only_by_user(client):
    url = mail_url(client, "견적")
    text = client.post(f"{url}/draft").json()["draft"]
    assert client.get(url).json()["draft"] is None
    client.patch(url, json={"draft": text, "needs_reply": True})
    assert client.get(url).json()["draft"] == text
    assert len(client.get("/api/emails?needs_reply=true").json()) == 1


def test_external_provider_blocked(client, monkeypatch):
    monkeypatch.setenv("AI_PROVIDER", "other")
    url = mail_url(client, "견적")
    assert client.post(f"{url}/analyze").status_code == 501


def test_mask():
    text = ai.mask("010-1234-5678 a@demo.example")
    assert text == "[전화번호] [이메일]"