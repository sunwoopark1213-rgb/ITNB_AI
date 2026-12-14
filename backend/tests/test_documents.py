import os
from io import BytesIO

import pytest
import pymupdf

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import AuditLog, Customer, Document, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"


@pytest.fixture(autouse=True)
def clean_database():
    with Session(engine) as db:
        for model in (Document, Customer, AuditLog, UserSession, User):
            db.execute(delete(model))
        db.commit()


@pytest.fixture
def client():
    email = "executive@test.example"
    with Session(engine) as db:
        db.add(
            User(
                email=email,
                name="테스트",
                role="executive",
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


def create_quote(client):
    customer = client.post("/api/customers", json={"name": "DEMO"}).json()
    data = {
        "kind": "quote",
        "customer_id": customer["id"],
        "issue_date": "2026-12-15",
        "items": [
            {"name": "=1+1", "quantity": 2, "unit_price": 15000},
            {"name": "B", "quantity": 1, "unit_price": 5},
        ],
    }
    response = client.post("/api/documents", json=data)
    assert response.status_code == 201
    return response.json(), data


def test_amounts(client):
    quote, _ = create_quote(client)
    assert quote["supply_amount"] == 30005
    assert quote["vat_amount"] == 3000
    assert quote["total_amount"] == 33005


def test_issued_document_is_locked(client):
    quote, data = create_quote(client)
    url = f"/api/documents/{quote['id']}"
    assert client.post(f"{url}/issue").status_code == 200
    assert client.put(url, json=data).status_code == 409
    assert client.delete(url).status_code == 409


def test_delivery_from_quote(client):
    quote, _ = create_quote(client)
    url = f"/api/documents/{quote['id']}"
    assert client.post(f"{url}/delivery").status_code == 409
    client.post(f"{url}/issue")
    delivery = client.post(f"{url}/delivery")
    assert delivery.status_code == 201
    assert delivery.json()["total_amount"] == 33005
    assert client.post(f"{url}/delivery").status_code == 409


def test_excel(client):
    quote, _ = create_quote(client)
    response = client.get(f"/api/documents/{quote['id']}/excel")
    assert response.status_code == 200
    sheet = load_workbook(BytesIO(response.content)).active
    assert sheet["A9"].value == "=1+1"
    assert sheet["A9"].data_type == "s"



def pdf_of(client, document_id):
    response = client.get(f"/api/documents/{document_id}/pdf")
    assert response.status_code == 200
    return pymupdf.open(stream=response.content, filetype="pdf")


def test_pdf_content(client):
    quote, _ = create_quote(client)
    text = "".join(page.get_text() for page in pdf_of(client, quote["id"]))
    assert "DEMO" in text
    assert "33,005" in text
    assert "=1+1" in text


def test_pdf_multiple_pages(client):
    quote, data = create_quote(client)
    data["items"] = [{"name": f"item {i}", "quantity": 1, "unit_price": 1}
                     for i in range(60)]
    assert client.put(f"/api/documents/{quote['id']}", json=data).status_code == 200
    pdf = pdf_of(client, quote["id"])
    assert pdf.page_count >= 2
    assert "item 59" in "".join(page.get_text() for page in pdf)

