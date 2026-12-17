import os
from io import BytesIO

import pymupdf
import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from docx import Document
from fastapi.testclient import TestClient
from openpyxl import Workbook
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import files
from app.db import engine
from app.main import app
from app.models import AuditLog, Template, TemplateGroup, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(files, "FILES_DIR", tmp_path)
    with Session(engine) as db:
        for model in (Template, TemplateGroup, AuditLog, UserSession, User):
            db.execute(delete(model))
        db.commit()


def login(role):
    email = f"{role}@test.example"
    with Session(engine) as db:
        db.add(
            User(
                email=email, name=role, role=role,
                password_hash=hash_password(PASSWORD),
            )
        )
        db.commit()
    client = TestClient(app)
    assert client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    ).status_code == 200
    return client


def xlsx_bytes(*labels):
    book = Workbook()
    sheet = book.active
    sheet.title = "견적서"
    for row, text in enumerate(labels, start=1):
        sheet.cell(row=row, column=1, value=text)
    buffer = BytesIO()
    book.save(buffer)
    return buffer.getvalue()


def make_group(client, name="DEMO 그룹"):
    return client.post("/api/template-groups", json={"name": name}).json()["id"]


def upload(client, group_id, data, name="양식.xlsx", **extra):
    return client.post(
        "/api/templates",
        files={"file": (name, data)},
        data={"name": "견적 양식", "group_id": str(group_id), "doc_type": "견적서", **extra},
    )


def test_upload_and_download():
    client = login("executive")
    data = xlsx_bytes("공급가액", "비고")
    response = upload(client, make_group(client), data)
    assert response.status_code == 201
    template = response.json()
    version = template["versions"][0]
    assert version["is_current"] is True
    assert "공급가액" in [item["text"] for item in version["analysis"]["labels"]]
    download = client.get(f"/api/templates/versions/{version['id']}/download")
    assert download.content == data


def test_rejects_bad_files():
    client = login("executive")
    group_id = make_group(client)
    assert upload(client, group_id, b"text", name="a.xlsx").status_code == 422
    assert upload(client, group_id, b"MZ", name="a.exe").status_code == 422
    assert upload(client, group_id, b"", name="a.csv").status_code == 422


def test_new_version_and_restore():
    client = login("executive")
    template = upload(client, make_group(client), xlsx_bytes("공급가액")).json()
    first_id = template["versions"][0]["id"]
    url = f"/api/templates/{template['id']}"

    second = client.post(
        f"{url}/versions",
        files={"file": ("v2.xlsx", xlsx_bytes("공급가액", "납기"))},
        data={"note": "납기 추가"},
    ).json()
    assert [v["version_no"] for v in second["versions"]] == [1, 2]
    assert second["current_version"]["version_no"] == 2
    assert "납기" in " ".join(second["versions"][1]["change_summary"])

    restored = client.post(f"/api/templates/versions/{first_id}/restore").json()
    current = [v for v in restored["versions"] if v["is_current"]]
    assert [v["version_no"] for v in current] == [1]
    assert len(restored["versions"]) == 2


def test_group_delete_rules():
    client = login("executive")
    group_id = make_group(client)
    other_id = make_group(client, "다른 그룹")
    template = upload(client, group_id, xlsx_bytes("합계")).json()
    assert client.delete(f"/api/template-groups/{group_id}").status_code == 409
    moved = client.patch(f"/api/templates/{template['id']}", json={"group_id": other_id})
    assert moved.status_code == 200
    assert client.delete(f"/api/template-groups/{group_id}").status_code == 204


def test_staff_read_only():
    boss = login("executive")
    template = upload(boss, make_group(boss), xlsx_bytes("합계")).json()
    staff = login("staff")
    assert len(staff.get("/api/templates").json()) == 1
    assert staff.post("/api/template-groups", json={"name": "x"}).status_code == 403
    assert upload(staff, 1, xlsx_bytes("합계")).status_code == 403
    version_id = template["versions"][0]["id"]
    assert staff.get(f"/api/templates/versions/{version_id}/download").status_code == 200


def test_docx_and_pdf_analysis():
    client = login("executive")
    group_id = make_group(client)

    document = Document()
    document.add_paragraph("{{고객사}}")
    document.add_paragraph("공급가액")
    document.add_table(rows=2, cols=3)
    buffer = BytesIO()
    document.save(buffer)
    docx = upload(client, group_id, buffer.getvalue(), name="a.docx").json()
    analysis = docx["versions"][0]["analysis"]
    assert analysis["placeholders"] == ["고객사"]
    assert analysis["tables"] == [{"rows": 2, "columns": 3}]

    pdf_document = pymupdf.open()
    pdf_document.new_page()
    pdf = upload(client, group_id, pdf_document.tobytes(), name="a.pdf").json()
    assert pdf["versions"][0]["analysis"]["pages"] == 1


def test_confirm_fields():
    client = login("executive")
    template = upload(client, make_group(client), xlsx_bytes("합계")).json()
    version_id = template["versions"][0]["id"]
    body = {"fields": [{"label": "합계", "required": True}]}
    result = client.put(f"/api/templates/versions/{version_id}/fields", json=body)
    fields = result.json()["fields"]
    assert fields[0]["label"] == "합계"
    assert fields[0]["required"] is True


def test_analysis_handles_spaced_labels_and_item_tables():
    book = Workbook()
    sheet = book.active
    sheet.title = "발주서"
    sheet["A3"], sheet["A4"], sheet["A5"] = "수 신", "납품 일자", "결제조건"
    headers = ["NO.", "모델 번호", "상세 내역", "수량 Q'ty", "단가", "합계"]
    for column, text in enumerate(headers, start=1):
        sheet.cell(row=8, column=column, value=text)
    sheet["A20"] = "공 급 가 액"
    buffer = BytesIO()
    book.save(buffer)

    client = login("executive")
    template = upload(client, make_group(client), buffer.getvalue()).json()
    analysis = template["versions"][0]["analysis"]
    labels = {item["text"]: item for item in analysis["labels"]}
    assert {"수신", "납품 일자", "결제조건", "공급가액"} <= set(labels)
    assert labels["수신"]["value_at"] == "발주서!B3"
    table = analysis["item_tables"][0]
    assert len(table["columns"]) == 6
    assert table["data_rows"] == 11


def test_reanalyze_keeps_confirmed_fields():
    client = login("executive")
    template = upload(client, make_group(client), xlsx_bytes("합계")).json()
    version_id = template["versions"][0]["id"]
    body = {"fields": [{"label": "합계", "required": True}]}
    client.put(f"/api/templates/versions/{version_id}/fields", json=body)
    result = client.post(f"/api/templates/versions/{version_id}/reanalyze")
    assert result.status_code == 200
    assert "cells" in result.json()["analysis"]
    assert result.json()["fields"][0]["label"] == "합계"