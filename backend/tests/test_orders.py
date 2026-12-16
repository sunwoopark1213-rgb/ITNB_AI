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
    Category,
    Customer,
    Document,
    PurchaseOrder,
    Supplier,
    User,
    UserSession,
)
from app.security import hash_password

PASSWORD = "test-only-password-123"
MODELS = (
    PurchaseOrder, Document, Supplier, Category, Customer, AuditLog,
    UserSession, User,
)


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
                name=role,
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


def make_supplier(client):
    return client.post("/api/suppliers", json={"name": "DEMO 공급사"}).json()["id"]


def order_data(supplier_id, **extra):
    return {
        "order_date": "2026-12-15",
        "supplier_id": supplier_id,
        "items": [
            {"name": "A", "quantity": 2, "unit_price": 15000},
            {"name": "B", "quantity": 1, "unit_price": 5},
        ],
        **extra,
    }


def create_order(client, **extra):
    response = client.post(
        "/api/purchase-orders", json=order_data(make_supplier(client), **extra)
    )
    assert response.status_code == 201
    return response.json()


def test_amounts_and_number():
    order = create_order(logged_in_client())
    assert order["supply_amount"] == 30005
    assert order["vat_amount"] == 3000
    assert order["total_amount"] == 33005
    assert order["number"].startswith("PO-20261215-")


def test_status_flow_and_permission():
    staff = logged_in_client("staff")
    boss = logged_in_client("executive")
    order = create_order(staff)
    url = f"/api/purchase-orders/{order['id']}"
    assert staff.post(f"{url}/status", json={"status": "ordered"}).status_code == 409
    assert staff.post(f"{url}/status", json={"status": "pending"}).status_code == 200
    assert staff.post(f"{url}/status", json={"status": "ordered"}).status_code == 403
    assert boss.post(f"{url}/status", json={"status": "ordered"}).status_code == 200
    assert boss.put(url, json=order_data(order["supplier_id"])).status_code == 409


def test_from_quote_has_zero_prices():
    client = logged_in_client()
    customer = client.post("/api/customers", json={"name": "DEMO"}).json()
    quote = client.post(
        "/api/documents",
        json={
            "kind": "quote",
            "customer_id": customer["id"],
            "issue_date": "2026-12-15",
            "items": [{"name": "A", "quantity": 3, "unit_price": 1000}],
        },
    ).json()
    supplier_id = make_supplier(client)
    body = {"supplier_id": supplier_id}
    assert client.post(
        f"/api/purchase-orders/from-quote/{quote['id']}", json=body
    ).status_code == 409

    client.post(f"/api/documents/{quote['id']}/issue")
    order = client.post(
        f"/api/purchase-orders/from-quote/{quote['id']}", json=body
    ).json()
    assert order["items"][0]["unit_price"] == 0
    assert order["items"][0]["quantity"] == 3
    url = f"/api/purchase-orders/{order['id']}"
    assert client.post(f"{url}/status", json={"status": "pending"}).status_code == 422

    data = order_data(supplier_id, customer_id=customer["id"])
    assert client.put(url, json=data).status_code == 200
    assert client.post(f"{url}/status", json={"status": "pending"}).status_code == 200


def test_summary_by_category():
    client = logged_in_client()
    category = client.post(
        "/api/categories", json={"group_name": "제품군", "name": "시험"}
    ).json()
    create_order(client, category_ids=[category["id"]])
    create_order(client)
    result = client.get("/api/purchase-orders/summary").json()
    rows = {row["label"]: row for row in result["rows"]}
    assert result["order_count"] == 2
    assert rows["제품군 / 시험"]["total"] == 33005
    assert rows["(분류 없음)"]["count"] == 1


def test_filters():
    client = logged_in_client()
    supplier_id = make_supplier(client)
    for date in ("2026-12-15", "2027-01-10"):
        data = order_data(supplier_id, order_date=date)
        assert client.post("/api/purchase-orders", json=data).status_code == 201
    december = client.get("/api/purchase-orders", params={"month": "2026-12"})
    assert len(december.json()) == 1
    assert len(client.get("/api/purchase-orders").json()) == 2