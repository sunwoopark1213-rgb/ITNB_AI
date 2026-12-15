import os
from datetime import datetime

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import notify, scheduler, work
from app.dashboard import KST
from app.db import engine
from app.main import app
from app.models import AuditLog, Event, Task, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("SLACK_ENABLED", "false")
    with Session(engine) as db:
        for model in (Event, Task, AuditLog, UserSession, User):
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


def test_preview():
    client = logged_in_client()
    client.post("/api/tasks", json={"title": "비밀 제목", "due_date": "2000-01-01"})
    text = client.get("/api/briefing").json()["text"]
    assert "지연 업무: 1건" in text
    assert "비밀 제목" not in text


def test_disabled():
    assert logged_in_client().post("/api/briefing/send").status_code == 409


def test_staff_cannot_send():
    client = logged_in_client("staff")
    assert client.post("/api/briefing/send").status_code == 403


def test_send_uses_webhook(monkeypatch):
    sent = []

    class Response:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

    def fake_urlopen(request, timeout):
        sent.append(request)
        return Response()

    monkeypatch.setenv("SLACK_ENABLED", "true")
    monkeypatch.setenv("SLACK_WEBHOOK_URL", "https://hooks.slack.com/services/test")
    monkeypatch.setattr(notify.urllib.request, "urlopen", fake_urlopen)
    assert logged_in_client().post("/api/briefing/send").status_code == 200
    assert len(sent) == 1


def test_completion_alert(monkeypatch):
    sent = []
    monkeypatch.setattr(work, "send_slack", sent.append)
    client = logged_in_client()
    task = client.post("/api/tasks", json={"title": "T"}).json()
    url = f"/api/tasks/{task['id']}"
    client.put(url, json={"title": "T", "status": "done"})
    client.put(url, json={"title": "T", "status": "done"})
    assert len(sent) == 1


def test_scheduler_sends_once(monkeypatch):
    monkeypatch.setenv("BRIEFING_TIME", "00:00")
    monkeypatch.setattr(scheduler, "send_slack", lambda text: True)
    now = datetime.now(KST)
    assert scheduler.run_once(now) is True
    assert scheduler.run_once(now) is False