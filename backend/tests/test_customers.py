import os

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import AuditLog, Customer, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"


@pytest.fixture(autouse=True)
def clean_database():
    with Session(engine) as db:
        for model in (Customer, AuditLog, UserSession, User):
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


def test_requires_login():
    assert TestClient(app).get("/api/customers").status_code == 401


def test_create_search_update():
    client = logged_in_client()
    created = client.post("/api/customers", json={"name": "DEMO 상사", "phone": ""})
    assert created.status_code == 201
    assert created.json()["phone"] is None

    assert len(client.get("/api/customers", params={"q": "demo"}).json()) == 1
    assert client.get("/api/customers", params={"q": "%"}).json() == []

    url = f"/api/customers/{created.json()['id']}"
    updated = client.put(url, json={"name": "DEMO 상사 2"})
    assert updated.json()["name"] == "DEMO 상사 2"


def test_duplicate_business_number():
    client = logged_in_client()
    first = {"name": "A", "business_number": "000-00-00000"}
    second = {"name": "B", "business_number": "0000000000"}
    assert client.post("/api/customers", json=first).status_code == 201
    assert client.post("/api/customers", json=second).status_code == 409


def test_blank_name():
    client = logged_in_client()
    assert client.post("/api/customers", json={"name": "   "}).status_code == 422


@pytest.mark.parametrize("role, expected", [("staff", 403), ("executive", 204)])
def test_delete_permission(role, expected):
    client = logged_in_client(role)
    customer_id = client.post("/api/customers", json={"name": "A"}).json()["id"]
    url = f"/api/customers/{customer_id}"
    assert client.delete(url).status_code == expected
    assert client.get(url).status_code == (404 if expected == 204 else 200)