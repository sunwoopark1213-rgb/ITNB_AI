import os

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import files
from app.db import engine
from app.main import app
from app.models import (
    AuditLog, Email, GeneratedDocument, PurchaseOrder, Supplier, Template,
    TemplateGroup, User, UserSession,
)
from app.security import hash_password
from app.suggest import parse_date

PASSWORD = "test-only-password-123"
LABELS = ["수신", "부서", "납품일자", "납품장소", "결제조건"]
FIELDS = [{"label": name, "required": name == "수신"} for name in LABELS]
COLUMNS = ["NO", "모델번호", "상세내역", "수량", "단가", "합계"]


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setenv("MAIL_PROVIDER", "demo")
    monkeypatch.setattr(files, "FILES_DIR", tmp_path)
    with Session(engine) as db:
        for model in (
            GeneratedDocument, PurchaseOrder, Supplier, Email, Template,
            TemplateGroup, AuditLog, UserSession, User,
        ):
            db.execute(delete(model))
        db.commit()


def login(name, role):
    email = f"{name}@test.example"
    with Session(engine) as db:
        db.add(User(email=email, name=name, role=role, password_hash=hash_password(PASSWORD)))
        db.commit()
    client = TestClient(app)
    assert client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    ).status_code == 200
    return client


def form_bytes():
    from io import BytesIO

    book = Workbook()
    sheet = book.active
    sheet.title = "발주서"
    for row, name in enumerate(LABELS, start=1):
        sheet.cell(row=row, column=1, value="{{" + name + "}}")
    for column, name in enumerate(COLUMNS, start=1):
        sheet.cell(row=8, column=column, value="{{품목." + name + "}}")
    sheet["A12"] = "합 계"
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def upload(client, confirm=True):
    group_id = client.post("/api/template-groups", json={"name": "그룹"}).json()["id"]
    template = client.post(
        "/api/templates",
        files={"file": ("발주서.xlsx", form_bytes())},
        data={"name": "발주서", "group_id": str(group_id), "doc_type": "발주서"},
    ).json()
    if confirm:
        version_id = template["versions"][0]["id"]
        client.put(f"/api/templates/versions/{version_id}/fields", json={"fields": FIELDS})
    return template["id"]


def test_suggest_from_order():
    boss = login("boss", "executive")
    template_id = upload(boss)
    supplier_id = boss.post("/api/suppliers", json={"name": "DEMO공급사"}).json()["id"]
    order = boss.post(
        "/api/purchase-orders",
        json={
            "order_date": "2026-12-15",
            "supplier_id": supplier_id,
            "delivery_date": "2026-12-31",
            "items": [{"name": "서버", "spec": "M-1", "quantity": 2, "unit_price": 15000}],
        },
    ).json()
    result = boss.post(
        "/api/suggest/order", json={"template_id": template_id, "source_id": order["id"]}
    ).json()
    assert result["values"]["수신"] == "DEMO공급사"
    assert result["values"]["납품일자"] == "2026-12-31"
    assert "납품장소" not in result["values"]
    assert result["items"] == [
        {"모델번호": "M-1", "상세내역": "서버", "수량": "2", "단가": "15000"}
    ]
    assert any("납품장소" in note for note in result["notes"])


def test_suggest_from_email():
    boss = login("boss", "executive")
    template_id = upload(boss)
    boss.post("/api/emails/sync")
    mail = next(m for m in boss.get("/api/emails").json() if "발주서 작성 요청" in m["subject"])
    result = boss.post(
        "/api/suggest/email", json={"template_id": template_id, "source_id": mail["id"]}
    ).json()
    assert result["values"]["수신"] == "DEMO상사"
    assert result["values"]["납품일자"] == "2026-12-28"
    assert result["values"]["납품장소"] == "DEMO 물류센터"
    assert len(result["items"]) == 2
    assert result["items"][0]["수량"] == "2"
    assert any("추측" in note for note in result["notes"])


def test_other_users_mail_is_not_readable():
    boss = login("boss", "executive")
    template_id = upload(boss)
    boss.post("/api/emails/sync")
    mail_id = boss.get("/api/emails").json()[0]["id"]
    other = login("other", "staff")
    response = other.post(
        "/api/suggest/email", json={"template_id": template_id, "source_id": mail_id}
    )
    assert response.status_code == 404


def test_requires_confirmed_fields():
    boss = login("boss", "executive")
    template_id = upload(boss, confirm=False)
    response = boss.post(
        "/api/suggest/order", json={"template_id": template_id, "source_id": 1}
    )
    assert response.status_code == 409


def test_parse_date():
    assert parse_date("2026년 12월 28일") == "2026-12-28"
    assert parse_date("2026.1.5") == "2026-01-05"
    assert parse_date("12/28") is None