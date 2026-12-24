import os

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import AuditLog, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"


@pytest.fixture(autouse=True)
def clean():
    with Session(engine) as db:
        for model in (AuditLog, UserSession, User):
            db.execute(delete(model))
        db.commit()


def sign_in(email):
    client = TestClient(app)
    response = client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    )
    assert response.status_code == 200
    return client


def make_client(role):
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
    return sign_in(email)


def new_user(admin):
    data = {
        "email": "new@test.example",
        "name": "새 직원",
        "role": "staff",
        "password": PASSWORD,
    }
    response = admin.post("/api/admin/users", json=data)
    assert response.status_code == 201
    return response.json()["id"]


def test_staff_forbidden():
    client = make_client("staff")
    assert client.get("/api/admin/users").status_code == 403
    assert client.get("/api/admin/audit").status_code == 403


def test_create_user():
    new_user(make_client("admin"))
    sign_in("new@test.example")


def test_deactivate_ends_session():
    admin = make_client("admin")
    user_id = new_user(admin)
    user = sign_in("new@test.example")
    admin.patch(f"/api/admin/users/{user_id}", json={"is_active": False})
    assert user.get("/api/auth/me").status_code == 401


def test_cannot_change_self():
    admin = make_client("admin")
    my_id = admin.get("/api/auth/me").json()["id"]
    response = admin.patch(f"/api/admin/users/{my_id}", json={"role": "staff"})
    assert response.status_code == 409


def test_audit_log():
    admin = make_client("admin")
    new_user(admin)
    actions = [row["action"] for row in admin.get("/api/admin/audit").json()]
    assert "user_create" in actions

def test_ceo_grants_and_protection():
    admin = make_client("admin")
    ordinary = make_client("executive")
    assert ordinary.get("/api/admin/users").status_code == 403
    url = "/api/admin/users"
    data = dict(name="CEO", email="ceo@test.example", password=PASSWORD,
                position="대표이사", role="executive")
    assert admin.post(url, json=data).status_code == 201
    ceo = sign_in(data["email"])
    uid = new_user(ceo)
    assert ceo.patch(f"{url}/{uid}", json={"position":"주임"}).json()["position"] == "주임"
    for changes in ({"role":"admin"}, {"role":"executive","position":"대표이사"}):
        assert ceo.patch(f"{url}/{uid}", json=changes).status_code == 403
    aid = admin.get("/api/auth/me").json()["id"]
    assert ceo.patch(f"{url}/{aid}", json={"is_active":False}).status_code == 403
    assert admin.patch(f"{url}/{uid}", json={"position":"사원"}).status_code == 422
