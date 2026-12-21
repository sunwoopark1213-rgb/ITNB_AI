from datetime import date, datetime, time, timedelta, timezone

from fastapi import APIRouter, Depends
from pydantic import AwareDatetime, BaseModel, ConfigDict
from sqlalchemy import and_, func, select
from sqlalchemy.orm import Session

from app.auth import get_current_user, get_db
from app.models import (
    Approval,
    Customer,
    Delivery,
    Event,
    Project,
    RecurringOccurrence,
    RecurringTask,
    Settlement,
    Task,
    Transaction,
    User,
)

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
    upcoming_deliveries: int
    delayed_deliveries: int
    pending_inspections: int
    overdue_inspections: int
    receivable_outstanding: int | None = None
    receivable_overdue_count: int | None = None
    receivable_overdue_amount: int | None = None
    payable_outstanding: int | None = None
    recurring_overdue: int = 0
    recurring_today: int = 0
    recurring_upcoming: int = 0
    today_events: list[TodayEvent]
    my_tasks: list[MyTask]


def count(db: Session, model, *conditions) -> int:
    return db.scalar(
        select(func.count()).select_from(model).where(model.is_active, *conditions)
    )


def settlement_counts(db: Session, today) -> dict:
    paid = func.coalesce(func.sum(Transaction.amount), 0)
    rows = db.execute(
        select(Settlement.kind, Settlement.amount, Settlement.due_date, paid)
        .outerjoin(
            Transaction,
            and_(Transaction.settlement_id == Settlement.id, Transaction.is_active),
        )
        .where(Settlement.status == "open")
        .group_by(Settlement.id)
    ).all()
    result = {
        "receivable_outstanding": 0,
        "receivable_overdue_count": 0,
        "receivable_overdue_amount": 0,
        "payable_outstanding": 0,
    }
    for kind, amount, due, paid_amount in rows:
        outstanding = max(amount - paid_amount, 0)
        if outstanding == 0:
            continue
        if kind == "receivable":
            result["receivable_outstanding"] += outstanding
            if due is not None and due < today:
                result["receivable_overdue_count"] += 1
                result["receivable_overdue_amount"] += outstanding
        else:
            result["payable_outstanding"] += outstanding
    return result


def recurring_counts(db: Session, today) -> dict:
    due = RecurringOccurrence.due_date

    def number(*conditions):
        return db.scalar(
            select(func.count())
            .select_from(RecurringOccurrence)
            .join(RecurringTask, RecurringTask.id == RecurringOccurrence.task_id)
            .where(
                RecurringOccurrence.status == "pending",
                RecurringTask.status == "active",
                *conditions,
            )
        )

    return {
        "recurring_overdue": number(due < today),
        "recurring_today": number(due == today),
        "recurring_upcoming": number(due > today, due <= today + timedelta(days=7)),
    }


def delivery_counts(db: Session, today) -> dict:
    pending = ("scheduled", "preparing")
    open_inspection = ("scheduled", "in_progress", "reinspect")

    def number(*conditions):
        return db.scalar(
            select(func.count())
            .select_from(Delivery)
            .where(Delivery.is_active, *conditions)
        )

    return {
        "upcoming_deliveries": number(
            Delivery.status.in_(pending),
            Delivery.scheduled_date >= today,
            Delivery.scheduled_date <= today + timedelta(days=7),
        ),
        "delayed_deliveries": number(
            Delivery.status.in_(pending), Delivery.scheduled_date < today
        ),
        "pending_inspections": number(
            Delivery.status == "delivered",
            Delivery.inspection_status.in_(open_inspection),
        ),
        "overdue_inspections": number(
            Delivery.status == "delivered",
            Delivery.inspection_status.in_(open_inspection),
            Delivery.inspection_scheduled_date < today,
        ),
    }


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
        **delivery_counts(db, today),
        **recurring_counts(db, today),
        **(settlement_counts(db, today) if user.role != "staff" else {}),
    )