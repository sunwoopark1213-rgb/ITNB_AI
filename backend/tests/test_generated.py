import os
from io import BytesIO

import pymupdf
import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from docx import Document
from fastapi.testclient import TestClient
from openpyxl import Workbook, load_workbook
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import files
from app.db import engine
from app.main import app
from app.models import (
    AuditLog, GeneratedDocument, Template, TemplateGroup, User, UserSession,
)
from app.security import hash_password

PASSWORD = "test-only-password-123"
FIELDS = [
    {"label": "고객사", "required": True},
    {"label": "공급가액", "required": True, "role": "supply"},
    {"label": "부가세", "role": "vat"},
    {"label": "합계", "role": "total"},
]


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(files, "FILES_DIR", tmp_path)
    with Session(engine) as db:
        for model in (GeneratedDocument, Template, TemplateGroup, AuditLog, UserSession, User):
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


def xlsx_bytes(merge=False):
    book = Workbook()
    sheet = book.active
    sheet.title = "견적서"
    for row, text in enumerate(["고객사", "공급가액", "부가세", "합계"], start=1):
        sheet.cell(row=row, column=1, value=text)
    if merge:
        sheet.merge_cells("A1:B1")
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def upload(client, data, name="양식.xlsx", fields=None):
    group_id = client.post("/api/template-groups", json={"name": "그룹"}).json()["id"]
    response = client.post(
        "/api/templates",
        files={"file": (name, data)},
        data={"name": "양식", "group_id": str(group_id), "doc_type": "견적서"},
    )
    assert response.status_code == 201
    template = response.json()
    if fields is not None:
        version_id = template["versions"][0]["id"]
        saved = client.put(
            f"/api/templates/versions/{version_id}/fields", json={"fields": fields}
        )
        assert saved.status_code == 200
    return template["id"]


def test_xlsx_preview_and_save():
    boss = login("boss", "executive")
    template_id = upload(boss, xlsx_bytes(), fields=FIELDS)
    values = {"고객사": "=1+1", "공급가액": "10,000"}
    body = {"template_id": template_id, "values": values}

    preview = boss.post("/api/generated/preview", json=body).json()
    assert preview["can_save"] is True
    shown = {row["label"]: row["value"] for row in preview["rows"]}
    assert shown["부가세"] == "1,000"
    assert shown["합계"] == "11,000"

    saved = boss.post("/api/generated", json={**body, "title": "시험 견적"})
    assert saved.status_code == 201
    assert saved.json()["status"] == "verified"
    download = boss.get(f"/api/generated/{saved.json()['id']}/download")
    sheet = load_workbook(BytesIO(download.content)).active
    assert sheet["B1"].value == "=1+1"
    assert sheet["B1"].data_type == "s"
    assert (sheet["B2"].value, sheet["B3"].value, sheet["B4"].value) == (10000, 1000, 11000)


def test_requires_confirmed_fields():
    boss = login("boss", "executive")
    template_id = upload(boss, xlsx_bytes())
    response = boss.post("/api/generated/preview", json={"template_id": template_id})
    assert response.status_code == 409


def test_missing_required_blocks_save():
    boss = login("boss", "executive")
    template_id = upload(boss, xlsx_bytes(), fields=FIELDS)
    body = {"template_id": template_id, "values": {"공급가액": "1000"}}
    assert boss.post("/api/generated/preview", json=body).json()["can_save"] is False
    assert boss.post("/api/generated", json={**body, "title": "x"}).status_code == 422


def test_wrong_vat_is_flagged():
    boss = login("boss", "executive")
    template_id = upload(boss, xlsx_bytes(), fields=FIELDS)
    values = {"고객사": "A", "공급가액": "10000", "부가세": "999"}
    result = boss.post(
        "/api/generated/preview", json={"template_id": template_id, "values": values}
    ).json()
    assert result["can_save"] is False
    assert any("1,000원" in item["message"] for item in result["issues"])


def test_merged_label_uses_next_column():
    boss = login("boss", "executive")
    fields = [{"label": "고객사", "required": True}]
    template_id = upload(boss, xlsx_bytes(merge=True), fields=fields)
    result = boss.post(
        "/api/generated/preview",
        json={"template_id": template_id, "values": {"고객사": "A"}},
    ).json()
    assert result["rows"][0]["target"] == "견적서!C1"


def test_docx_fill_across_runs():
    boss = login("boss", "executive")
    document = Document()
    paragraph = document.add_paragraph()
    paragraph.add_run("{{고")
    paragraph.add_run("객사}}")
    buffer = BytesIO()
    document.save(buffer)
    template_id = upload(
        boss, buffer.getvalue(), "a.docx", [{"label": "고객사", "required": True}]
    )
    saved = boss.post(
        "/api/generated",
        json={"template_id": template_id, "title": "문서", "values": {"고객사": "DEMO상사"}},
    ).json()
    assert saved["status"] == "verified"
    download = boss.get(f"/api/generated/{saved['id']}/download")
    text = "\n".join(p.text for p in Document(BytesIO(download.content)).paragraphs)
    assert "DEMO상사" in text and "{{" not in text


def test_pdf_is_unsupported():
    boss = login("boss", "executive")
    pdf = pymupdf.open()
    pdf.new_page()
    template_id = upload(boss, pdf.tobytes(), "a.pdf", [])
    result = boss.post("/api/generated/preview", json={"template_id": template_id}).json()
    assert result["can_save"] is False
    assert "지원하지 않" in result["issues"][0]["message"]


def test_access_control():
    boss = login("boss", "executive")
    template_id = upload(boss, xlsx_bytes(), fields=FIELDS)
    first = login("staff1", "staff")
    second = login("staff2", "staff")
    values = {"고객사": "A", "공급가액": "1000"}
    saved = first.post(
        "/api/generated", json={"template_id": template_id, "title": "x", "values": values}
    ).json()
    url = f"/api/generated/{saved['id']}/download"
    assert first.get(url).status_code == 200
    assert second.get(url).status_code == 404
    assert boss.get(url).status_code == 200



SCALARS = [
    {"label": "수신", "required": True},
    {"label": "납품일자"},
    {"label": "공급가액", "role": "supply"},
    {"label": "부가세", "role": "vat"},
    {"label": "합계", "role": "total"},
]


def order_form():
    book = Workbook()
    sheet = book.active
    sheet.title = "발주서"
    sheet["A1"] = "{{수신}} 귀중"
    sheet["B2"] = "{{납품일자}}"
    sheet["B3"] = "{{공급가액}}"
    sheet["B4"] = "{{부가세}}"
    sheet["B5"] = "{{합계}}"
    for column, name in enumerate(["NO", "모델번호", "수량", "단가", "합계"], start=1):
        sheet.cell(row=8, column=column, value="{{품목." + name + "}}")
    sheet["A11"] = "합 계"
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def order_template(client):
    return upload(client, order_form(), "발주서.xlsx", SCALARS)


def preview_order(client, template_id, values, items):
    body = {"template_id": template_id, "values": values, "items": items}
    return body, client.post("/api/generated/preview", json=body).json()


def test_placeholder_form_with_item_rows():
    boss = login("boss", "executive")
    template_id = order_template(boss)
    version = boss.get(f"/api/templates/{template_id}").json()["versions"][0]
    assert version["analysis"]["item_placeholders"][0]["capacity"] == 3

    items = [
        {"모델번호": "A-1", "수량": "2", "단가": "1,000"},
        {"모델번호": "B-2", "수량": "1", "단가": "500"},
    ]
    values = {"수신": "DEMO상사", "납품일자": "2026-12-20"}
    body, preview = preview_order(boss, template_id, values, items)
    assert preview["can_save"] is True

    saved = boss.post("/api/generated", json={**body, "title": "발주서"})
    assert saved.status_code == 201
    assert saved.json()["status"] == "verified"
    download = boss.get(f"/api/generated/{saved.json()['id']}/download")
    sheet = load_workbook(BytesIO(download.content)).active
    assert sheet["A1"].value == "DEMO상사 귀중"
    assert sheet["B2"].value == "2026-12-20"
    assert (sheet["B3"].value, sheet["B4"].value, sheet["B5"].value) == (2500, 250, 2750)
    assert [sheet["A8"].value, sheet["A9"].value] == [1, 2]
    assert [sheet[c].value for c in ("B8", "C8", "D8", "E8")] == ["A-1", 2, 1000, 2000]
    assert sheet["E9"].value == 500
    assert sheet["A10"].value is None


def test_too_many_items_block_save():
    boss = login("boss", "executive")
    items = [{"모델번호": f"M{i}", "수량": "1", "단가": "100"} for i in range(4)]
    _, result = preview_order(boss, order_template(boss), {"수신": "A"}, items)
    assert result["can_save"] is False
    assert any("줄" in item["message"] for item in result["issues"])


def test_blank_optional_placeholder_is_cleared():
    boss = login("boss", "executive")
    template_id = order_template(boss)
    items = [{"모델번호": "A", "수량": "1", "단가": "100"}]
    body, _ = preview_order(boss, template_id, {"수신": "A"}, items)
    saved = boss.post("/api/generated", json={**body, "title": "x"}).json()
    download = boss.get(f"/api/generated/{saved['id']}/download")
    sheet = load_workbook(BytesIO(download.content)).active
    assert sheet["B2"].value is None
    assert all(
        "{{" not in str(cell.value)
        for row in sheet.iter_rows()
        for cell in row
        if cell.value is not None
    )


def test_wrong_item_amount_is_flagged():
    boss = login("boss", "executive")
    items = [{"모델번호": "A", "수량": "2", "단가": "1000", "합계": "1"}]
    _, result = preview_order(boss, order_template(boss), {"수신": "A"}, items)
    assert result["can_save"] is False
    assert any("2,000원" in item["message"] for item in result["issues"])


def test_items_are_required_when_form_has_item_table():
    boss = login("boss", "executive")
    _, result = preview_order(boss, order_template(boss), {"수신": "A"}, [])
    assert result["can_save"] is False
    assert any("품목" in item["message"] for item in result["issues"])