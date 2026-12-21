import os
from datetime import datetime, timedelta

import pytest

if not os.environ.get("POSTGRES_DB", "").endswith("_test"):
    raise RuntimeError("테스트 DB(_test)에서만 실행할 수 있습니다.")

from fastapi.testclient import TestClient
from sqlalchemy import delete
from sqlalchemy.orm import Session

from app import reminders
from app.db import engine
from app.main import app
from app.models import KST, AuditLog, Customer, Holiday, RecurringTask, User, UserSession
from app.security import hash_password

PASSWORD = "test-only-password-123"
BASE = "/api/recurring"
TODAY = datetime.now(KST).date()
PAST = "2000-01-01"


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv("SLACK_ENABLED", "false")
    with Session(engine) as db:
        for model in (RecurringTask, Holiday, Customer, AuditLog, UserSession, User):
            db.execute(delete(model))
        db.commit()


def login(name="boss", role="executive"):
    email = f"{name}@test.example"
    with Session(engine) as db:
        db.add(User(email=email, name=name, role=role, password_hash=hash_password(PASSWORD)))
        db.commit()
    client = TestClient(app)
    assert client.post(
        "/api/auth/login", json={"email": email, "password": PASSWORD}
    ).status_code == 200
    return client


def user_id(client):
    return client.get("/api/auth/me").json()["id"]


def create_task(client, **extra):
    body = {
        "title": "월 정기점검", "frequency": "monthly", "month_day": 15,
        "start_date": "2027-01-10", **extra,
    }
    response = client.post(f"{BASE}/tasks", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def occurrences(client, task_id, state="pending"):
    return client.get(
        f"{BASE}/occurrences", params={"task_id": task_id, "state": state}
    ).json()


def complete(client, occurrence_id, **extra):
    body = {"completed_date": TODAY.isoformat(), "result": "normal", **extra}
    return client.post(f"{BASE}/occurrences/{occurrence_id}/complete", json=body)


def test_only_managers_manage_tasks():
    staff = login("staff1", "staff")
    body = {"title": "T", "frequency": "daily", "start_date": "2027-01-01"}
    assert staff.post(f"{BASE}/tasks", json=body).status_code == 403


def test_create_makes_first_occurrence():
    boss = login()
    task = create_task(boss)
    assert task["next_due"] == "2027-01-15"
    assert isinstance(task["days_until"], int)
    pending = occurrences(boss, task["id"])
    assert len(pending) == 1 and pending[0]["seq"] == 1


def test_complete_creates_next_occurrence():
    boss = login()
    task = create_task(boss)
    first = occurrences(boss, task["id"])[0]
    done = complete(boss, first["id"], note="이상 없음").json()
    assert (done["status"], done["result"]) == ("done", "normal")
    nxt = occurrences(boss, task["id"])
    assert (nxt[0]["due_date"], nxt[0]["seq"]) == ("2027-02-15", 2)
    assert len(occurrences(boss, task["id"], "done")) == 1


def test_checklist_rules():
    boss = login()
    task = create_task(boss, checklist=["전원 확인", "로그 확인"])
    first = occurrences(boss, task["id"])[0]["id"]
    assert complete(boss, first, checked=[True]).status_code == 422
    assert complete(boss, first, checked=[True, False]).status_code == 422
    ok = complete(boss, first, checked=[True, False], note="로그 서버 점검 중")
    assert ok.status_code == 200
    second = occurrences(boss, task["id"])[0]["id"]
    needs_note = complete(boss, second, result="action_needed", checked=[True, True])
    assert needs_note.status_code == 422


def test_skip_needs_a_reason():
    boss = login()
    task = create_task(boss)
    first = occurrences(boss, task["id"])[0]["id"]
    url = f"{BASE}/occurrences/{first}/skip"
    assert boss.post(url, json={"reason": ""}).status_code == 422
    assert boss.post(url, json={"reason": "고객사 휴무"}).status_code == 200
    assert occurrences(boss, task["id"])[0]["due_date"] == "2027-02-15"


def test_pause_resume_and_end():
    boss = login()
    task = create_task(boss)
    url = f"{BASE}/tasks/{task['id']}"
    assert boss.post(f"{url}/pause").json()["status"] == "paused"
    first = occurrences(boss, task["id"])[0]["id"]
    assert complete(boss, first).status_code == 200
    assert occurrences(boss, task["id"]) == []  # 중지 중에는 다음 예정이 생기지 않음
    assert boss.post(f"{url}/resume").json()["next_due"] == "2027-02-15"
    assert boss.post(f"{url}/end").json()["status"] == "ended"
    assert occurrences(boss, task["id"]) == []


def test_max_count_ends_the_task():
    boss = login()
    task = create_task(boss, max_count=2)
    for _ in range(2):
        complete(boss, occurrences(boss, task["id"])[0]["id"])
    assert boss.get(f"{BASE}/tasks/{task['id']}").json()["status"] == "ended"
    assert occurrences(boss, task["id"]) == []


def test_update_recomputes_the_next_due():
    boss = login()
    task = create_task(boss)
    body = {
        "title": "월 정기점검", "frequency": "monthly", "month_day": 20,
        "start_date": "2027-01-10",
    }
    response = boss.put(f"{BASE}/tasks/{task['id']}", json=body)
    assert response.json()["next_due"] == "2027-01-20"
    assert len(occurrences(boss, task["id"])) == 1


def test_only_the_assignee_can_complete():
    boss = login()
    staff = login("staff1", "staff")
    other = login("staff2", "staff")
    task = create_task(boss, assignee_id=user_id(staff))
    first = occurrences(boss, task["id"])[0]["id"]
    assert complete(other, first).status_code == 403
    assert complete(staff, first).status_code == 200
    shared = create_task(boss, title="공용")
    assert complete(other, occurrences(boss, shared["id"])[0]["id"]).status_code == 200


def test_holiday_shift():
    admin = login("admin", "admin")
    boss = login()
    holiday = {"holiday_date": "2027-01-04", "name": "시험 휴일"}
    assert boss.post(f"{BASE}/holidays", json=holiday).status_code == 403
    assert admin.post(f"{BASE}/holidays", json=holiday).status_code == 201
    task = create_task(boss, month_day=2, start_date="2027-01-01", shift="next")
    assert task["next_due"] == "2027-01-05"


def test_reminders_are_sent_once_without_titles(monkeypatch):
    boss = login()
    start = (TODAY + timedelta(days=3)).isoformat()
    create_task(boss, frequency="daily", month_day=None, start_date=start, lead_days=[3])
    sent = []
    monkeypatch.setattr(reminders, "send_slack", lambda text: sent.append(text) or True)
    monkeypatch.setenv("REMINDER_TIME", "00:00")
    now = datetime.now(KST)
    assert reminders.run_reminders(now) is True
    assert reminders.run_reminders(now) is False
    assert len(sent) == 1 and "예정 임박: 1건" in sent[0]
    assert "월 정기점검" not in sent[0]


def test_dashboard_briefing_and_chat():
    boss = login()
    create_task(boss, title="점검A", frequency="daily", month_day=None, start_date=PAST)
    assert boss.get("/api/dashboard").json()["recurring_overdue"] == 1
    answer = boss.post("/api/chat", json={"question": "정기 업무 현황"}).json()["text"]
    assert "점검A" in answer
    text = boss.get("/api/briefing").json()["text"]
    assert "정기 업무: 오늘 0건, 7일 내 0건, 지연 1건" in text