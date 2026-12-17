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