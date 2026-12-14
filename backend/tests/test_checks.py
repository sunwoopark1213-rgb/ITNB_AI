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
    Attachment,
    AuditLog,
    Customer,
    Document,
    Product,
    User,
    UserSession,
)
from app.security import hash_password

PASSWORD = "test-only-password-123"
MODELS = (Attachment, Document, Product, Customer, AuditLog, UserSession, User)


@pytest.fixture(autouse=True)
def clean_database():
    with Session(engine) as db:
        for model in MODELS:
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


def create_quote(client, unit_price):
    customer = client.post("/api/customers", json={"name": "DEMO"}).json()
    data = {
        "kind": "quote",
        "customer_id": customer["id"],
        "issue_date": "2026-12-15",
        "items": [{"name": "A", "quantity": 1, "unit_price": unit_price}],
    }
    return client.post("/api/documents", json=data).json()


def test_price_difference():
    client = logged_in_client()
    product = {"name": "A", "unit_price": 1000}
    assert client.post("/api/products", json=product).status_code == 201
    quote = create_quote(client, 900)
    result = client.get(f"/api/checks/documents/{quote['id']}").json()
    assert result["ok"] is False
    assert "기준 1,000원" in result["issues"][0]["message"]


def test_invoice_mismatch():
    client = logged_in_client()
    quote = create_quote(client, 1000)
    with Session(engine) as db:
        invoice = Attachment(
            category="tax_invoice",
            filename="a.pdf",
            stored_name="a" * 32,
            content_type="application/pdf",
            size=1,
            document_id=quote["id"],
            supply_amount=1000,
            vat_amount=200,
        )
        db.add(invoice)
        db.commit()
        invoice_id = invoice.id
    result = client.get(f"/api/checks/files/{invoice_id}").json()
    levels = [issue["level"] for issue in result["issues"]]
    assert levels == ["error", "error"]


def test_staff_cannot_edit_prices():
    client = logged_in_client("staff")
    product = {"name": "A", "unit_price": 1}
    assert client.post("/api/products", json=product).status_code == 403