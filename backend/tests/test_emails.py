import os
from email.message import EmailMessage

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import files, mail_sources
from app.db import engine
from app.main import app
from app.models import AuditLog, Email, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setenv("MAIL_PROVIDER", "demo")  # 테스트는 실제 서버에 접속하지 않음
    monkeypatch.setattr(files, "FILES_DIR", tmp_path)
    with Session(engine) as db:
        for model in (Email, AuditLog, UserSession, User):
            db.execute(delete(model))
        db.commit()


def logged_in_client(role="executive"):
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


def test_sync_twice():
    client = logged_in_client()
    assert client.post("/api/emails/sync").json() == {"new": 4, "failed": 0}
    assert client.post("/api/emails/sync").json() == {"new": 0, "failed": 0}


def test_other_user_cannot_read():
    owner = logged_in_client()
    owner.post("/api/emails/sync")
    email_id = owner.get("/api/emails").json()[0]["id"]
    other = logged_in_client("admin")
    assert other.get("/api/emails").json() == []
    assert other.get(f"/api/emails/{email_id}").status_code == 404


def test_update():
    client = logged_in_client()
    client.post("/api/emails/sync")
    email_id = client.get("/api/emails").json()[0]["id"]
    response = client.patch(
        f"/api/emails/{email_id}", json={"category": "quote", "is_important": True}
    )
    assert response.json()["category"] == "quote"
    assert response.json()["is_important"] is True


def test_pop3_owner_only(monkeypatch):
    monkeypatch.setenv("MAIL_PROVIDER", "pop3")
    monkeypatch.setenv("MAIL_OWNER_EMAIL", "someone@test.example")
    client = logged_in_client()
    assert client.post("/api/emails/sync").status_code == 403


def test_parse_html():
    message = EmailMessage()
    message["Subject"] = "한글 제목"
    message.set_content("<p>안녕하세요</p><script>x()</script>", subtype="html")
    data = mail_sources.parse_message(message.as_bytes())
    assert data["subject"] == "한글 제목"
    assert data["body"] == "안녕하세요"


def test_pop3_never_deletes(monkeypatch):
    class FakePOP3:
        def __init__(self, *args, **kwargs):
            pass

        def user(self, value):
            pass

        def pass_(self, value):
            pass

        def uidl(self):
            return b"+OK", [b"1 abc"], 0

        def list(self, number):
            return b"+OK 1 100"

        def retr(self, number):
            return b"+OK", [b"Subject: hi", b"", b"body"], 0

        def dele(self, number):
            raise AssertionError("삭제하면 안 됩니다.")

        def quit(self):
            pass

    monkeypatch.setattr(mail_sources.poplib, "POP3_SSL", FakePOP3)
    monkeypatch.setenv("HIWORKS_USER", "test")
    monkeypatch.setenv("HIWORKS_PASSWORD", "test")
    assert [uid for uid, _ in mail_sources.fetch_pop3(set())] == ["abc"]


def test_attachment_download():
    client = logged_in_client()
    client.post("/api/emails/sync")
    mails = client.get("/api/emails").json()
    mail = next(m for m in mails if m["attachment_names"])
    url = f"/api/emails/{mail['id']}/attachments"
    assert client.get(f"{url}/0").content.startswith("품목".encode())
    assert client.get(f"{url}/5").status_code == 404