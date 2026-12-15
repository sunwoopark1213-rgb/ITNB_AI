import os

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import AuditLog, Category, Supplier, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"
CATEGORY = {"group_name": "제품군", "name": "시험"}


@pytest.fixture(autouse=True)
def clean_database():
    with Session(engine) as db:
        for model in (Supplier, Category, AuditLog, UserSession, User):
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


def test_duplicate_business_number():
    client = logged_in_client()
    first = {"name": "A", "business_number": "000-00-00000"}
    second = {"name": "B", "business_number": "0000000000"}
    assert client.post("/api/suppliers", json=first).status_code == 201
    assert client.post("/api/suppliers", json=second).status_code == 409


def test_staff_cannot_delete_supplier():
    client = logged_in_client("staff")
    supplier = client.post("/api/suppliers", json={"name": "A"}).json()
    assert client.delete(f"/api/suppliers/{supplier['id']}").status_code == 403


def test_staff_cannot_add_category():
    client = logged_in_client("staff")
    assert client.post("/api/categories", json=CATEGORY).status_code == 403


def test_duplicate_category():
    client = logged_in_client()
    assert client.post("/api/categories", json=CATEGORY).status_code == 201
    assert client.post("/api/categories", json=CATEGORY).status_code == 409


def test_deleted_category_can_be_restored():
    client = logged_in_client()
    first = client.post("/api/categories", json=CATEGORY).json()
    assert client.delete(f"/api/categories/{first['id']}").status_code == 204
    second = client.post("/api/categories", json=CATEGORY).json()
    assert second["id"] == first["id"]