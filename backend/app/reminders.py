import os
from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import engine
from app.models import RecurringAlert, RecurringOccurrence, RecurringTask
from app.notify import send_slack

LABELS = {"lead": "예정 임박", "due": "오늘 마감", "overdue": "지연"}


def collect(db: Session, today: date) -> list:
    rows = db.execute(
        select(RecurringOccurrence, RecurringTask)
        .join(RecurringTask, RecurringTask.id == RecurringOccurrence.task_id)
        .where(RecurringOccurrence.status == "pending", RecurringTask.status == "active")
    ).all()
    sent = {
        (a.occurrence_id, a.kind)
        for a in db.scalars(select(RecurringAlert).where(RecurringAlert.alert_date == today))
    }
    alerts = []
    for occurrence, task in rows:
        days = (occurrence.due_date - today).days
        kind = None
        if days == 0:
            kind = "due"
        elif days > 0 and days in (task.lead_days or []):
            kind = "lead"
        elif (
            days < 0
            and task.repeat_alert_days
            and (-days - 1) % task.repeat_alert_days == 0
        ):
            kind = "overdue"
        if kind and (occurrence.id, kind) not in sent:
            alerts.append((occurrence.id, kind))
    return alerts


def message(alerts: list, today: date) -> str:
    lines = [f"[DEMO] 정기 업무 알림 ({today})"]
    for kind, label in LABELS.items():
        ids = [f"#{i}" for i, k in alerts if k == kind]
        if ids:
            lines.append(f"{label}: {len(ids)}건 ({', '.join(ids[:10])})")
    return "\n".join(lines)


def run_reminders(now: datetime) -> bool:
    target = os.getenv("REMINDER_TIME", "")  # 예: 09:00, 비우면 알림 안 보냄
    if not target or now.strftime("%H:%M") < target:
        return False
    today = now.date()
    with Session(engine) as db:
        alerts = collect(db, today)
        if not alerts or not send_slack(message(alerts, today)):
            return False
        for occurrence_id, kind in alerts:
            db.add(RecurringAlert(occurrence_id=occurrence_id, kind=kind, alert_date=today))
        db.commit()
    return True