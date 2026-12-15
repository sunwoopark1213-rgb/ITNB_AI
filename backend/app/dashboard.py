from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import get_current_user, get_db
from app.models import Approval, Customer, Event, Project, Task, User

router = APIRouter(prefix="/api/dashboard", tags=["dashboard"])
KST = timezone(timedelta(hours=9))


class TodayEvent(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    location: str | None
    start_at: AwareDatetime


class MyTask(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    due_date: date | None


class Dashboard(BaseModel):
    customers: int
    active_projects: int
    open_tasks: int
    overdue_tasks: int
    pending_approvals: int
    today_events: list[TodayEvent]
    my_tasks: list[MyTask]


def count(db: Session, model, *conditions) -> int:
    return db.scalar(
        select(func.count()).select_from(model).where(model.is_active, *conditions)
    )


@router.get("", response_model=Dashboard)
def dashboard(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    today = datetime.now(KST).date()
    start = datetime.combine(today, time.min, tzinfo=KST)
    end = start + timedelta(days=1)

    events = db.scalars(
        select(Event)
        .where(Event.is_active, Event.start_at < end, Event.end_at >= start)
        .order_by(Event.start_at)
        .limit(10)
    ).all()
    tasks = db.scalars(
        select(Task)
        .where(Task.is_active, Task.assignee_id == user.id, Task.status != "done")
        .order_by(Task.due_date.asc().nulls_last(), Task.id)
        .limit(5)
    ).all()

    return Dashboard(
        pending_approvals=db.scalar(
            select(func.count())
            .select_from(Approval)
            .where(Approval.status == "pending", Approval.approver_id == user.id)
        ),
        customers=count(db, Customer),
        active_projects=count(db, Project, Project.status == "active"),
        open_tasks=count(db, Task, Task.status != "done"),
        overdue_tasks=count(db, Task, Task.status != "done", Task.due_date < today),
        today_events=[TodayEvent.model_validate(e) for e in events],
        my_tasks=[MyTask.model_validate(t) for t in tasks],
    )