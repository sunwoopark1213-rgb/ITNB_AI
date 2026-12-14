import os
from datetime import datetime, timedelta, timezone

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
    Event,
    Project,
    Task,
    User,
    UserSession,
)
from app.security import hash_password

PASSWORD = "test-only-password-123"


@pytest.fixture(autouse=True)
def clean_database():
    with Session(engine) as db:
        for model in (Event, Task, Project, Customer, AuditLog, UserSession, User):
            db.execute(delete(model))
        db.commit()


def test_requires_login():
    assert TestClient(app).get("/api/dashboard").status_code == 401


def test_counts():
    email = "staff@test.example"
    with Session(engine) as db:
        db.add(
            User(
                email=email,
                name="테스트",
                role="staff",
                password_hash=hash_password(PASSWORD),
            )
        )
        db.commit()
    client = TestClient(app)
    client.post("/api/auth/login", json={"email": email, "password": PASSWORD})
    me = client.get("/api/auth/me").json()
    now = datetime.now(timezone(timedelta(hours=9)))

    requests = [
        ("/api/customers", {"name": "DEMO"}),
        ("/api/projects", {"name": "P", "status": "active"}),
        (
            "/api/tasks",
            {"title": "T", "assignee_id": me["id"], "due_date": "2000-01-01"},
        ),
        (
            "/api/events",
            {"title": "E", "start_at": now.isoformat(), "end_at": now.isoformat()},
        ),
    ]
    for path, data in requests:
        assert client.post(path, json=data).status_code == 201

    result = client.get("/api/dashboard").json()
    assert result["customers"] == 1
    assert result["active_projects"] == 1
    assert result["open_tasks"] == 1
    assert result["overdue_tasks"] == 1
    assert len(result["today_events"]) == 1
    assert len(result["my_tasks"]) == 1