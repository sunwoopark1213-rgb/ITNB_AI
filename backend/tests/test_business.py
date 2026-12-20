import os

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session
from datetime import datetime

from app.models import KST

from app.db import engine
from app.main import app
from app.models import AuditLog, Customer, Deal, Target, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"
BASE = "/api/business"


@pytest.fixture(autouse=True)
def clean():
    with Session(engine) as db:
        for model in (Deal, Target, Customer, AuditLog, UserSession, User):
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


def customer(client, name="DEMO"):
    return client.post("/api/customers", json={"name": name}).json()["id"]


def ordered(client, demo=False, amount=1_000_000, date="2020-03-10", name="DEMO"):
    body = {
        "title": "D", "customer_id": customer(client, name), "status": "ordered",
        "order_amount": amount, "order_date": date, "is_demo": demo,
    }
    response = client.post(f"{BASE}/deals", json=body)
    assert response.status_code == 201
    return response.json()


def revenue(client, deal_id, amount=400_000, cost=300_000, date="2020-04-05"):
    return client.post(
        f"{BASE}/deals/{deal_id}/revenues",
        json={"rev_date": date, "amount": amount, "cost_amount": cost},
    )


def summary(client, year=2020, mode="actual"):
    return client.get(f"{BASE}/summary", params={"year": year, "mode": mode}).json()


def test_manager_only():
    staff = login("staff")
    assert staff.get(f"{BASE}/summary").status_code == 403
    assert staff.get(f"{BASE}/deals").status_code == 403


def test_deal_rules():
    client = login()
    cid = customer(client)
    base = {"title": "D", "customer_id": cid}
    assert client.post(f"{BASE}/deals", json={**base, "status": "ordered"}).status_code == 422
    early = {**base, "status": "pipeline", "order_amount": 100}
    assert client.post(f"{BASE}/deals", json=early).status_code == 422
    future = {**base, "status": "ordered", "order_amount": 100, "order_date": "2999-01-01"}
    assert client.post(f"{BASE}/deals", json=future).status_code == 422


def test_revenue_rules_and_margin():
    client = login()
    deal = ordered(client)
    url = f"{BASE}/deals/{deal['id']}/revenues"
    assert client.post(url, json={"rev_date": "2020-03-01", "amount": 1}).status_code == 422
    assert client.post(url, json={"rev_date": "2999-01-01", "amount": 1}).status_code == 422
    assert revenue(client, deal["id"]).status_code == 201
    over = client.post(url, json={"rev_date": "2020-05-01", "amount": 600_001})
    assert over.status_code == 409
    latest = revenue(client, deal["id"], amount=600_000, cost=0, date="2020-05-01").json()
    assert latest["revenue_total"] == 1_000_000
    assert latest["gross_profit"] == 700_000
    assert latest["margin"] == 70.0
    pipeline = client.post(
        f"{BASE}/deals",
        json={"title": "P", "customer_id": customer(client), "status": "pipeline"},
    ).json()
    assert revenue(client, pipeline["id"]).status_code == 409


def test_summary_numbers_and_rates():
    boss = login("executive")
    admin = login("admin")
    deal = ordered(boss)
    revenue(boss, deal["id"])
    assert boss.put(f"{BASE}/targets/2020", json={"items": []}).status_code == 403
    items = [
        {"period_type": "year", "period": 0, "metric": "revenue", "amount": 2_000_000},
        {"period_type": "month", "period": 4, "metric": "revenue", "amount": 500_000},
    ]
    assert admin.put(f"{BASE}/targets/2020", json={"items": items}).status_code == 200
    data = summary(boss)
    assert data["has_data"] is True
    assert data["months"][2]["orders"] == 1_000_000
    assert data["months"][3]["revenue"] == 400_000
    assert data["months"][3]["gross_profit"] == 100_000
    assert data["months"][3]["revenue_rate"] == 80.0
    assert data["quarters"][1]["revenue_target"] == 500_000
    assert data["annual"]["revenue_rate"] == 20.0
    assert data["annual"]["order_rate"] is None
    assert data["backlog"] == 600_000
    assert data["by_customer"][0]["name"] == "DEMO"


def test_actual_and_demo_are_never_mixed():
    client = login()
    ordered(client, demo=False, amount=1_000_000)
    ordered(client, demo=True, amount=7_000_000)
    assert summary(client, mode="actual")["annual"]["orders"] == 1_000_000
    assert summary(client, mode="demo")["annual"]["orders"] == 7_000_000
    assert len(client.get(f"{BASE}/deals", params={"mode": "demo"}).json()) == 1


def test_cancel_rules():
    client = login()
    with_revenue = ordered(client)
    revenue(client, with_revenue["id"])
    assert client.post(f"{BASE}/deals/{with_revenue['id']}/cancel").status_code == 409
    clean_deal = ordered(client)
    assert client.post(f"{BASE}/deals/{clean_deal['id']}/cancel").status_code == 200
    assert revenue(client, clean_deal["id"]).status_code == 409


def test_reference_size_is_not_added_to_results():
    client = login()
    body = {
        "title": "HS", "customer_id": customer(client, "HS 효성"), "status": "pipeline",
        "reference_size": 10_000_000_000, "participation_amount": 2_000_000_000,
        "is_demo": False,
    }
    assert client.post(f"{BASE}/deals", json=body).status_code == 201
    data = summary(client, year=2020)
    assert data["reference"]["reference_size_total"] == 10_000_000_000
    assert data["reference"]["participation_total"] == 2_000_000_000
    assert data["annual"]["orders"] == 0
    assert data["annual"]["revenue"] == 0
    assert data["has_data"] is False


def test_report_text():
    client = login()
    deal = ordered(client, demo=True)
    revenue(client, deal["id"])
    text = client.get(
        f"{BASE}/report", params={"year": 2020, "month": 4, "mode": "demo"}
    ).json()["text"]
    assert "DEMO" in text
    assert "합산하지 않습니다" in text
    assert "400,000원" in text



def test_chat_business_is_manager_only():
    boss = login()
    today = datetime.now(KST).date().isoformat()
    deal = ordered(boss, date=today)
    revenue(boss, deal["id"], date=today)
    answer = boss.post("/api/chat", json={"question": "올해 매출 현황"}).json()["text"]
    assert "실제 실적" in answer
    assert "400,000원" in answer
    reply = login("staff").post("/api/chat", json={"question": "올해 매출 현황"}).json()["text"]
    assert "관리자·임원만" in reply


def test_briefing_business_line_has_no_amounts():
    boss = login()
    assert "경영 실적: 입력된 데이터 없음" in boss.get("/api/briefing").json()["text"]
    today = datetime.now(KST).date().isoformat()
    deal = ordered(boss, date=today, amount=987_654_321)
    revenue(boss, deal["id"], amount=500_000_000, cost=0, date=today)
    text = boss.get("/api/briefing").json()["text"]
    assert "월 매출 달성률" in text
    assert "987,654,321" not in text and "500,000,000" not in text