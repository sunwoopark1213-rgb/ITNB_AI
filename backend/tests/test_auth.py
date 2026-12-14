import os

import pytest

# 테이블을 비우므로 테스트 DB가 아니면 즉시 중단
if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import AuditLog, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"


@pytest.fixture(autouse=True)
def clean_database():
    with Session(engine) as db:
        for model in (AuditLog, UserSession, User):
            db.execute(delete(model))
        db.commit()


@pytest.fixture
def client():
    return TestClient(app)


def create_user(role="staff", is_active=True):
    email = f"{role}@test.example"
    with Session(engine) as db:
        db.add(
            User(
                email=email,
                name="테스트",
                role=role,
                is_active=is_active,
                password_hash=hash_password(PASSWORD),
            )
        )
        db.commit()
    return email


def login(client, email, password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_login_and_logout(client):
    email = create_user()
    assert login(client, email).status_code == 200
    assert client.get("/api/auth/me").json()["email"] == email
    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/auth/me").status_code == 401


def test_wrong_password(client):
    email = create_user()
    assert login(client, email, "wrong-password").status_code == 401


def test_lock_after_five_failures(client):
    email = create_user()
    for _ in range(5):
        assert login(client, email, "wrong-password").status_code == 401
    assert login(client, email).status_code == 429


def test_inactive_user(client):
    email = create_user(is_active=False)
    assert login(client, email).status_code == 401


@pytest.mark.parametrize(
    "role, expected", [("admin", 200), ("executive", 403), ("staff", 403)]
)
def test_admin_permission(client, role, expected):
    email = create_user(role=role)
    login(client, email)
    assert client.get("/api/auth/admin-check").status_code == expected