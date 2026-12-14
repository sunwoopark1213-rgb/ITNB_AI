import os

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import files
from app.db import engine
from app.main import app
from app.models import Attachment, AuditLog, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"
PDF = b"%PDF-1.4 test"


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    monkeypatch.setattr(files, "FILES_DIR", tmp_path)
    with Session(engine) as db:
        for model in (Attachment, AuditLog, UserSession, User):
            db.execute(delete(model))
        db.commit()


@pytest.fixture
def client():
    email = "staff@test.example"
    with Session(engine) as db:
        db.add(
            User(
                email=email,
                name="테스트",
                role="staff",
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


def upload(client, name="a.pdf", content=PDF, **data):
    return client.post(
        "/api/files",
        files={"file": (name, content)},
        data={"category": "other", **data},
    )


def test_upload_and_download(client):
    response = upload(client, name="계약서.pdf")
    assert response.status_code == 201
    download = client.get(f"/api/files/{response.json()['id']}/download")
    assert download.content == PDF


def test_fake_file_rejected(client):
    assert upload(client, content=b"<script></script>").status_code == 422
    assert upload(client, name="a.exe").status_code == 422


def test_tax_invoice_requires_amounts(client):
    assert upload(client, category="tax_invoice").status_code == 422
    response = upload(
        client,
        category="tax_invoice",
        issue_date="2026-12-15",
        supply_amount="1000",
        vat_amount="100",
    )
    assert response.status_code == 201


def test_staff_cannot_delete(client):
    file_id = upload(client).json()["id"]
    assert client.delete(f"/api/files/{file_id}").status_code == 403