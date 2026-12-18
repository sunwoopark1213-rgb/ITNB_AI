import os
from datetime import timedelta
from uuid import uuid4

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import (
    KST, Attachment, AuditLog, Customer, Document, Settlement, Supplier,
    Transaction, User, UserSession,
)
from app.security import hash_password
from datetime import datetime

PASSWORD = "test-only-password-123"
PAST = "2000-01-01"


@pytest.fixture(autouse=True)
def clean():
    with Session(engine) as db:
        for model in (
            Transaction, Settlement, Attachment, Document, Supplier, Customer,
            AuditLog, UserSession, User,
        ):
            db.execute(delete(model))
        db.commit()


def login(role="executive"):
    email = f"{role}@test.example"
    with Session(engine) as db:
        db.add(User(email=email, name=role, role=role, password_hash=hash_password(PASSWORD)))
        db.commit()
    client = TestClient(app)
    assert client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    ).status_code == 200
    return client


def document(client, issue=True):
    customer = client.post("/api/customers", json={"name": "DEMO"}).json()
    created = client.post(
        "/api/documents",
        json={
            "kind": "delivery",
            "customer_id": customer["id"],
            "issue_date": "2026-12-15",
            "items": [{"name": "A", "quantity": 2, "unit_price": 1000}],
        },
    ).json()
    if issue:
        client.post(f"/api/documents/{created['id']}/issue")
    return created["id"], customer["id"]


def receivable(client, **extra):
    document_id, _ = document(client)
    body = {"kind": "receivable", "title": "T", "document_id": document_id, **extra}
    response = client.post("/api/settlements", json=body)
    assert response.status_code == 201
    return response.json()


def deposit(client, settlement_id, amount, date=PAST):
    return client.post(
        "/api/transactions",
        json={
            "tx_date": date, "direction": "deposit", "amount": amount,
            "settlement_id": settlement_id,
        },
    )


def add_invoice(supply=2000, vat=200):
    with Session(engine) as db:
        invoice = Attachment(
            category="tax_invoice", filename="a.pdf", stored_name=uuid4().hex,
            content_type="application/pdf", size=1, supply_amount=supply, vat_amount=vat,
        )
        db.add(invoice)
        db.commit()
        return invoice.id


def check(client, settlement_id):
    result = client.get(f"/api/settlements/{settlement_id}/check").json()
    return result, [item["message"] for item in result["issues"]]


def test_manager_only():
    staff = login("staff")
    assert staff.get("/api/settlements").status_code == 403
    assert staff.get("/api/settlements/summary").status_code == 403
    assert staff.post("/api/transactions", json={}).status_code == 403


def test_amount_defaults_to_document_total():
    client = login()
    settlement = receivable(client)
    assert settlement["amount"] == 2200
    assert settlement["counterparty_name"] == "DEMO"
    assert (settlement["state"], settlement["outstanding"]) == ("unpaid", 2200)


def test_payment_flow():
    client = login()
    settlement = receivable(client)
    sid = settlement["id"]
    assert deposit(client, sid, 1000).status_code == 201
    partial = client.get(f"/api/settlements/{sid}").json()
    assert (partial["state"], partial["paid_amount"], partial["outstanding"]) == ("partial", 1000, 1200)
    assert deposit(client, sid, 1201).status_code == 409
    assert deposit(client, sid, 1200).status_code == 201
    assert client.get(f"/api/settlements/{sid}").json()["state"] == "paid"
    assert len(client.get("/api/settlements", params={"state": "paid"}).json()) == 1


def test_direction_and_date_rules():
    client = login()
    settlement = receivable(client)
    wrong = {
        "tx_date": PAST, "direction": "withdrawal", "amount": 100,
        "settlement_id": settlement["id"],
    }
    assert client.post("/api/transactions", json=wrong).status_code == 409

    supplier = client.post("/api/suppliers", json={"name": "공급사"}).json()
    payable = client.post(
        "/api/settlements",
        json={"kind": "payable", "title": "P", "supplier_id": supplier["id"], "amount": 1000},
    ).json()
    assert deposit(client, payable["id"], 100).status_code == 409
    assert deposit(client, settlement["id"], 100, date="2999-01-01").status_code == 422


def test_cancel_rules():
    client = login()
    paid = receivable(client)
    deposit(client, paid["id"], 100)
    assert client.post(f"/api/settlements/{paid['id']}/cancel").status_code == 409
    clean_one = receivable(client)
    assert client.post(f"/api/settlements/{clean_one['id']}/cancel").status_code == 200
    assert deposit(client, clean_one["id"], 100).status_code == 409


def test_check_reports_mismatch_and_missing_invoice():
    client = login()
    settlement = receivable(client, amount=1000)
    result, texts = check(client, settlement["id"])
    assert result["ok"] is False
    assert any("합계" in text and "다릅니다" in text for text in texts)
    assert any("세금계산서" in text and "누락" in text for text in texts)


def test_check_clean():
    client = login()
    settlement = receivable(client, invoice_file_id=add_invoice())
    result, _ = check(client, settlement["id"])
    assert result == {"ok": True, "issues": []}


def test_summary_and_aging():
    client = login()
    _, customer_id = document(client)
    due = (datetime.now(KST).date() - timedelta(days=45)).isoformat()
    settlement = client.post(
        "/api/settlements",
        json={
            "kind": "receivable", "title": "S", "customer_id": customer_id,
            "amount": 5000, "due_date": due,
        },
    ).json()
    deposit(client, settlement["id"], 1000)
    result = client.get("/api/settlements/summary").json()
    assert result["receivable"]["outstanding"] == 4000
    assert result["receivable"]["overdue_outstanding"] == 4000
    aging = {row["label"]: row for row in result["aging"]}
    assert (aging["31~60일"]["count"], aging["31~60일"]["outstanding"]) == (1, 4000)
    assert result["top_receivables"][0]["name"] == "DEMO"


def test_deleting_a_transaction_restores_outstanding():
    client = login()
    settlement = receivable(client)
    transaction = deposit(client, settlement["id"], 1000).json()
    assert client.delete(f"/api/transactions/{transaction['id']}").status_code == 204
    again = client.get(f"/api/settlements/{settlement['id']}").json()
    assert (again["paid_amount"], again["outstanding"]) == (0, 2200)



def test_dashboard_receivables_are_manager_only():
    boss = login()
    receivable(boss, due_date=PAST)
    data = boss.get("/api/dashboard").json()
    assert data["receivable_outstanding"] == 2200
    assert data["receivable_overdue_count"] == 1
    assert login("staff").get("/api/dashboard").json()["receivable_outstanding"] is None


def test_briefing_has_counts_only():
    boss = login()
    receivable(boss, due_date=PAST)
    text = boss.get("/api/briefing").json()["text"]
    assert "미수금 연체: 1건" in text
    assert "2,200" not in text


def test_chat_receivables():
    boss = login()
    receivable(boss, due_date=PAST)
    answer = boss.post("/api/chat", json={"question": "미수금 현황"}).json()["text"]
    assert "연체 1건" not in answer and "기한이 지난 미수금 1건" in answer
    staff = login("staff")
    reply = staff.post("/api/chat", json={"question": "미수금 현황"}).json()["text"]
    assert "관리자·임원만" in reply