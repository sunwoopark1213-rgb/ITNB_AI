from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import recurrence
from app.auth import audit, get_current_user, get_db, require_roles
from app.models import (
    KST, Attachment, Customer, Document, Holiday, Project, RecurringOccurrence,
    RecurringTask, User,
)
from app.work import check_reference, save

router = APIRouter(prefix="/api/recurring", tags=["recurring"])
manager = require_roles("admin", "executive")
admin_only = require_roles("admin")
MANAGER_ROLES = ("admin", "executive")


def today() -> date:
    return datetime.now(KST).date()


class TaskIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    target: str | None = Field(default=None, max_length=200)
    customer_id: int | None = None
    project_id: int | None = None
    assignee_id: int | None = None
    frequency: Literal["daily", "weekly", "monthly", "yearly"]
    repeat_every: int = Field(default=1, ge=1, le=60)
    weekdays: list[int] = Field(default_factory=list, max_length=7)
    month_day: int | None = Field(default=None, ge=1, le=31)
    month: int | None = Field(default=None, ge=1, le=12)
    start_date: date
    end_date: date | None = None
    max_count: int | None = Field(default=None, ge=1, le=1000)
    shift: Literal["none", "prev", "next"] = "none"
    lead_days: list[int] = Field(default_factory=lambda: [1], max_length=10)
    repeat_alert_days: int | None = Field(default=None, ge=1, le=30)
    checklist: list[str] = Field(default_factory=list, max_length=30)
    memo: str | None = Field(default=None, max_length=2000)

    @field_validator("target", "memo")
    @classmethod
    def empty_to_none(cls, value):
        return value or None

    @field_validator("weekdays")
    @classmethod
    def check_weekdays(cls, value):
        if any(not 0 <= day <= 6 for day in value):
            raise ValueError("요일 값이 올바르지 않습니다.")
        return sorted(set(value))

    @field_validator("lead_days")
    @classmethod
    def check_lead_days(cls, value):
        if any(not 1 <= day <= 60 for day in value):
            raise ValueError("알림 시점은 1~60일 전이어야 합니다.")
        return sorted(set(value), reverse=True)

    @field_validator("checklist")
    @classmethod
    def check_checklist(cls, value):
        items = [item.strip() for item in value]
        if any(not item or len(item) > 200 for item in items):
            raise ValueError("점검표 항목은 1~200자여야 합니다.")
        return items

    @model_validator(mode="after")
    def check_dates(self):
        if self.end_date and self.end_date < self.start_date:
            raise ValueError("종료일이 시작일보다 빠를 수 없습니다.")
        return self


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    target: str | None
    customer_id: int | None
    customer_name: str | None
    project_id: int | None
    project_name: str | None
    assignee_id: int | None
    assignee_name: str | None
    frequency: str
    repeat_every: int
    weekdays: list[int]
    month_day: int | None
    month: int | None
    start_date: date
    end_date: date | None
    max_count: int | None
    shift: str
    lead_days: list[int]
    repeat_alert_days: int | None
    checklist: list[str]
    memo: str | None
    status: str
    next_due: date | None
    is_overdue: bool
    days_until: int | None
    done_count: int


class OccurrenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    task_id: int
    task_title: str
    task_status: str
    customer_name: str | None
    assignee_id: int | None
    assignee_name: str | None
    seq: int
    due_date: date
    status: str
    is_overdue: bool
    days_until: int | None
    completed_date: date | None
    completed_by_name: str | None
    result: str | None
    note: str | None
    checklist: list[str]
    checklist_results: list[dict] | None
    document_id: int | None
    file_id: int | None


class CompleteIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    completed_date: date
    result: Literal["normal", "action_needed"]
    note: str | None = Field(default=None, max_length=1000)
    checked: list[bool] = Field(default_factory=list, max_length=30)
    document_id: int | None = None
    file_id: int | None = None

    @field_validator("note")
    @classmethod
    def empty_to_none(cls, value):
        return value or None


class SkipIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    reason: str = Field(min_length=1, max_length=500)


class HolidayIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    holiday_date: date
    name: str = Field(min_length=1, max_length=100)


class HolidayOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    holiday_date: date
    name: str


def holiday_dates(db: Session) -> set:
    return set(db.scalars(select(Holiday.holiday_date)))


def rule_of(task: RecurringTask) -> recurrence.Rule:
    return recurrence.Rule(
        frequency=task.frequency, interval=task.repeat_every,
        start_date=task.start_date, weekdays=list(task.weekdays or []),
        month_day=task.month_day, month=task.month, end_date=task.end_date,
        max_count=task.max_count, shift=task.shift,
    )


def ensure_pending(db: Session, task: RecurringTask):
    """진행 중인 규칙에는 항상 '다음 예정' 한 건만 있도록 맞춤"""
    if task.status != "active" or any(o.status == "pending" for o in task.occurrences):
        return
    last = max(task.occurrences, key=lambda o: o.seq, default=None)
    found = recurrence.next_due(
        rule_of(task), last.seq if last else 0,
        last.due_date if last else None, holiday_dates(db),
    )
    if found is None:
        task.status = "ended"
        return
    seq, due = found
    task.occurrences.append(RecurringOccurrence(seq=seq, due_date=due, status="pending"))


def find_task(db: Session, task_id: int, lock=False) -> RecurringTask:
    task = db.get(RecurringTask, task_id, with_for_update=lock)
    if task is None:
        raise HTTPException(status_code=404, detail="정기 업무를 찾을 수 없습니다.")
    return task


def find_occurrence(db: Session, occurrence_id: int, lock=False) -> RecurringOccurrence:
    occurrence = db.get(RecurringOccurrence, occurrence_id, with_for_update=lock)
    if occurrence is None:
        raise HTTPException(status_code=404, detail="일정을 찾을 수 없습니다.")
    return occurrence


def apply_task(db: Session, task: RecurringTask, data: TaskIn):
    check_reference(db, Customer, data.customer_id, task.customer_id)
    check_reference(db, Project, data.project_id, task.project_id)
    check_reference(db, User, data.assignee_id, task.assignee_id)
    task.title, task.target = data.title, data.target
    task.customer_id, task.project_id = data.customer_id, data.project_id
    task.assignee_id = data.assignee_id
    task.frequency, task.repeat_every = data.frequency, data.repeat_every
    task.weekdays, task.month_day, task.month = data.weekdays, data.month_day, data.month
    task.start_date, task.end_date, task.max_count = data.start_date, data.end_date, data.max_count
    task.shift, task.lead_days = data.shift, data.lead_days
    task.repeat_alert_days, task.checklist, task.memo = (
        data.repeat_alert_days, data.checklist, data.memo,
    )


def require_actor(user: User, occurrence: RecurringOccurrence):
    assignee = occurrence.task.assignee_id
    if user.role not in MANAGER_ROLES and assignee not in (None, user.id):
        raise HTTPException(status_code=403, detail="담당자만 처리할 수 있습니다.")


@router.get("/tasks", response_model=list[TaskOut])
def list_tasks(
    status: Literal["active", "paused", "ended"] | None = None,
    assignee_id: int | None = None,
    customer_id: int | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(RecurringTask)
    if status:
        query = query.where(RecurringTask.status == status)
    if assignee_id is not None:
        query = query.where(RecurringTask.assignee_id == assignee_id)
    if customer_id is not None:
        query = query.where(RecurringTask.customer_id == customer_id)
    query = query.order_by(RecurringTask.id.desc()).limit(limit).offset(offset)
    return db.scalars(query).all()


@router.get("/tasks/{task_id}", response_model=TaskOut)
def get_task(
    task_id: int, user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return find_task(db, task_id)


@router.post("/tasks", response_model=TaskOut, status_code=201)
def create_task(
    data: TaskIn, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    task = RecurringTask(status="active", created_by=user.id)
    apply_task(db, task, data)
    db.add(task)
    db.flush()
    ensure_pending(db, task)
    return save(db, task, TaskOut, "recurring_task", "create", request, user)


@router.put("/tasks/{task_id}", response_model=TaskOut)
def update_task(
    task_id: int, data: TaskIn, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    task = find_task(db, task_id, lock=True)
    if task.status == "ended":
        raise HTTPException(status_code=409, detail="종료된 정기 업무는 수정할 수 없습니다.")
    apply_task(db, task, data)
    if task.status == "active":  # 규칙이 바뀌었을 수 있으므로 다음 예정을 다시 계산
        for occurrence in [o for o in task.occurrences if o.status == "pending"]:
            task.occurrences.remove(occurrence)
        db.flush()
        ensure_pending(db, task)
    return save(db, task, TaskOut, "recurring_task", "update", request, user)


@router.post("/tasks/{task_id}/pause", response_model=TaskOut)
def pause_task(
    task_id: int, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    task = find_task(db, task_id, lock=True)
    if task.status != "active":
        raise HTTPException(status_code=409, detail="진행 중인 업무만 일시중지할 수 있습니다.")
    task.status = "paused"
    return save(db, task, TaskOut, "recurring_task", "pause", request, user)


@router.post("/tasks/{task_id}/resume", response_model=TaskOut)
def resume_task(
    task_id: int, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    task = find_task(db, task_id, lock=True)
    if task.status != "paused":
        raise HTTPException(status_code=409, detail="일시중지된 업무만 재개할 수 있습니다.")
    task.status = "active"
    ensure_pending(db, task)
    return save(db, task, TaskOut, "recurring_task", "resume", request, user)


@router.post("/tasks/{task_id}/end", response_model=TaskOut)
def end_task(
    task_id: int, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    task = find_task(db, task_id, lock=True)
    if task.status == "ended":
        raise HTTPException(status_code=409, detail="이미 종료되었습니다.")
    for occurrence in task.occurrences:
        if occurrence.status == "pending":
            occurrence.status = "cancelled"
    task.status = "ended"
    return save(db, task, TaskOut, "recurring_task", "end", request, user)


@router.get("/occurrences", response_model=list[OccurrenceOut])
def list_occurrences(
    state: Literal["pending", "overdue", "today", "upcoming", "done", "skipped"] | None = None,
    task_id: int | None = None,
    assignee_id: int | None = None,
    from_date: date | None = None,
    to_date: date | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = today()
    query = select(RecurringOccurrence).join(
        RecurringTask, RecurringTask.id == RecurringOccurrence.task_id
    )
    due = RecurringOccurrence.due_date
    if state is None:
        query = query.where(RecurringOccurrence.status != "cancelled")
    elif state == "pending":
        query = query.where(RecurringOccurrence.status == "pending")
    elif state in ("done", "skipped"):
        query = query.where(RecurringOccurrence.status == state)
    else:
        query = query.where(
            RecurringOccurrence.status == "pending", RecurringTask.status == "active"
        )
        query = query.where(
            {"overdue": due < now, "today": due == now, "upcoming": due > now}[state]
        )
    if task_id is not None:
        query = query.where(RecurringOccurrence.task_id == task_id)
    if assignee_id is not None:
        query = query.where(RecurringTask.assignee_id == assignee_id)
    if from_date:
        query = query.where(due >= from_date)
    if to_date:
        query = query.where(due <= to_date)
    descending = state in ("done", "skipped")
    query = query.order_by(due.desc() if descending else due.asc(), RecurringOccurrence.id)
    return db.scalars(query.limit(limit).offset(offset)).all()


@router.post("/occurrences/{occurrence_id}/complete", response_model=OccurrenceOut)
def complete_occurrence(
    occurrence_id: int, data: CompleteIn, request: Request,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    occurrence = find_occurrence(db, occurrence_id, lock=True)
    require_actor(user, occurrence)
    if occurrence.status != "pending":
        raise HTTPException(status_code=409, detail="이미 처리된 일정입니다.")
    if data.completed_date > today():
        raise HTTPException(status_code=422, detail="완료일에는 미래 날짜를 입력할 수 없습니다.")

    task = occurrence.task
    items = list(task.checklist or [])
    if len(data.checked) != len(items):
        raise HTTPException(status_code=422, detail="점검표 항목 수가 맞지 않습니다.")
    unchecked = [item for item, ok in zip(items, data.checked) if not ok]
    if unchecked and not data.note:
        raise HTTPException(
            status_code=422,
            detail="체크하지 않은 항목이 있습니다. 사유를 메모에 적으세요. "
            f"({', '.join(unchecked[:3])})",
        )
    if data.result == "action_needed" and not data.note:
        raise HTTPException(status_code=422, detail="조치가 필요한 내용을 메모에 적으세요.")
    check_reference(db, Document, data.document_id, occurrence.document_id)
    if data.file_id not in (None, occurrence.file_id):
        attachment = db.get(Attachment, data.file_id)
        if attachment is None or not attachment.is_active:
            raise HTTPException(status_code=422, detail="점검 보고서 파일을 확인하세요.")

    occurrence.status = "done"
    occurrence.completed_date, occurrence.completed_by = data.completed_date, user.id
    occurrence.result, occurrence.note = data.result, data.note
    occurrence.checklist_results = [
        {"item": item, "checked": ok} for item, ok in zip(items, data.checked)
    ]
    occurrence.document_id, occurrence.file_id = data.document_id, data.file_id
    db.flush()
    ensure_pending(db, task)
    return save(db, occurrence, OccurrenceOut, "recurring_occurrence", "complete", request, user)


@router.post("/occurrences/{occurrence_id}/skip", response_model=OccurrenceOut)
def skip_occurrence(
    occurrence_id: int, data: SkipIn, request: Request,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    occurrence = find_occurrence(db, occurrence_id, lock=True)
    require_actor(user, occurrence)
    if occurrence.status != "pending":
        raise HTTPException(status_code=409, detail="이미 처리된 일정입니다.")
    occurrence.status, occurrence.note = "skipped", data.reason
    occurrence.completed_by = user.id
    db.flush()
    ensure_pending(db, occurrence.task)
    return save(db, occurrence, OccurrenceOut, "recurring_occurrence", "skip", request, user)


@router.get("/holidays", response_model=list[HolidayOut])
def list_holidays(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return db.scalars(select(Holiday).order_by(Holiday.holiday_date)).all()


@router.post("/holidays", response_model=HolidayOut, status_code=201)
def create_holiday(
    data: HolidayIn, request: Request,
    user: User = Depends(admin_only), db: Session = Depends(get_db),
):
    if db.scalar(select(Holiday.id).where(Holiday.holiday_date == data.holiday_date)):
        raise HTTPException(status_code=409, detail="이미 등록된 날짜입니다.")
    holiday = Holiday(holiday_date=data.holiday_date, name=data.name)
    db.add(holiday)
    return save(db, holiday, HolidayOut, "holiday", "create", request, user)


@router.delete("/holidays/{holiday_id}", status_code=204)
def delete_holiday(
    holiday_id: int, request: Request,
    user: User = Depends(admin_only), db: Session = Depends(get_db),
):
    holiday = db.get(Holiday, holiday_id)
    if holiday is None:
        raise HTTPException(status_code=404, detail="공휴일을 찾을 수 없습니다.")
    audit(
        db, "holiday_delete", request, user_id=user.id, email=user.email,
        target_type="holiday", target_id=holiday.id,
    )
    db.delete(holiday)
    db.commit()
    return Response(status_code=204)