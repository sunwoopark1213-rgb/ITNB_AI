import os

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app.db import engine
from app.main import app
from app.models import AuditLog, Customer, Project, Task, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"


@pytest.fixture(autouse=True)
def clean_database():
    with Session(engine) as db:
        for model in (Task, Project, Customer, AuditLog, UserSession, User):
            db.execute(delete(model))
        db.commit()


def logged_in_client(role="executive"):
    email = f"{role}@test.example"
    with Session(engine) as db:
        db.add(
            User(
                email=email,
                name="테스트",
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


def create(client, path, data):
    response = client.post(path, json=data)
    assert response.status_code == 201
    return response.json()


def test_project_and_task_flow():
    client = logged_in_client()
    me = client.get("/api/auth/me").json()
    customer = create(client, "/api/customers", {"name": "DEMO 상사"})
    project = create(
        client, "/api/projects", {"name": "P", "customer_id": customer["id"]}
    )
    assert project["customer_name"] == "DEMO 상사"

    data = {"title": "T", "project_id": project["id"], "assignee_id": me["id"]}
    task = create(client, "/api/tasks", data)
    assert task["project_name"] == "P"
    assert task["assignee_name"] == "테스트"

    updated = client.put(f"/api/tasks/{task['id']}", json={**data, "status": "done"})
    assert updated.status_code == 200
    params = {"status": "done", "assignee_id": me["id"]}
    assert len(client.get("/api/tasks", params=params).json()) == 1


def test_invalid_reference():
    client = logged_in_client()
    response = client.post("/api/tasks", json={"title": "T", "project_id": 999999})
    assert response.status_code == 422


def test_invalid_dates():
    client = logged_in_client()
    data = {"name": "P", "start_date": "2026-12-20", "due_date": "2026-12-19"}
    assert client.post("/api/projects", json=data).status_code == 422


def test_project_with_tasks_cannot_be_deleted():
    client = logged_in_client()
    project = create(client, "/api/projects", {"name": "P"})
    task = create(client, "/api/tasks", {"title": "T", "project_id": project["id"]})
    project_url = f"/api/projects/{project['id']}"
    assert client.delete(project_url).status_code == 409
    assert client.delete(f"/api/tasks/{task['id']}").status_code == 204
    assert client.delete(project_url).status_code == 204


def test_staff_cannot_delete():
    client = logged_in_client("staff")
    task = create(client, "/api/tasks", {"title": "T"})
    assert client.delete(f"/api/tasks/{task['id']}").status_code == 403