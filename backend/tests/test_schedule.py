import os

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import AuditLog, Event, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"
EVENT = {
    "title": "DEMO 회의",
    "start_at": "2026-12-15T10:00:00+09:00",
    "end_at": "2026-12-15T11:00:00+09:00",
}


@pytest.fixture(autouse=True)
def clean_database():
    with Session(engine) as db:
        for model in (Event, AuditLog, UserSession, User):
            db.execute(delete(model))
        db.commit()


@pytest.fixture
def client():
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
    test_client = TestClient(app)
    response = test_client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200
    return test_client


def test_create_and_filter(client):
    assert client.post("/api/events", json=EVENT).status_code == 201
    december = {"start": "2026-12-01T00:00:00Z", "end": "2027-01-01T00:00:00Z"}
    january = {"start": "2027-01-01T00:00:00Z", "end": "2027-02-01T00:00:00Z"}
    assert len(client.get("/api/events", params=december).json()) == 1
    assert client.get("/api/events", params=january).json() == []


def test_end_before_start(client):
    data = {**EVENT, "end_at": "2026-12-15T09:00:00+09:00"}
    assert client.post("/api/events", json=data).status_code == 422


def test_timezone_required(client):
    data = {**EVENT, "start_at": "2026-12-15T10:00:00"}
    assert client.post("/api/events", json=data).status_code == 422


def test_staff_cannot_delete(client):
    event_id = client.post("/api/events", json=EVENT).json()["id"]
    assert client.delete(f"/api/events/{event_id}").status_code == 403