from datetime import datetime, time, timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import audit, get_current_user, get_db
from app.business import build_summary, money, percent
from app.dashboard import KST, settlement_counts
from app.emails import source_name
from app.models import (
    Approval,
    Customer,
    Delivery,
    Document,
    Email,
    Event,
    Project,
    RecurringOccurrence,
    RecurringTask,
    Task,
    User,
)

router = APIRouter(prefix="/api", tags=["assistant"])
LIMIT = 10
HELP = (
    "이렇게 물어보세요: 지연 업무, 내 업무, 오늘 일정, 이번 주 일정, "
    "진행 프로젝트, 미회신 메일, 견적 현황, 또는 등록된 고객사 이름"
)


class Question(BaseModel):
    question: str = Field(min_length=1, max_length=500)


class Text(BaseModel):
    text: str


def section(db: Session, title, query, line) -> str:
    total = db.scalar(select(func.count()).select_from(query.subquery()))
    rows = db.scalars(query.limit(LIMIT)).all()
    body = [f"- {line(row)}" for row in rows] or ["- 없음"]
    if total > LIMIT:
        body.append(f"- 외 {total - LIMIT}건")
    return "\n".join([f"{title} ({total}건)", *body])


def day_start(offset=0):
    today = datetime.now(KST).date() + timedelta(days=offset)
    return datetime.combine(today, time.min, tzinfo=KST)


def open_tasks(db, title, *conditions):
    query = (
        select(Task)
        .where(Task.is_active, Task.status != "done", *conditions)
        .order_by(Task.due_date.asc().nulls_last(), Task.id)
    )
    return section(
        db, title, query,
        lambda t: f"{t.title} (마감 {t.due_date or '없음'}, "
        f"담당 {t.assignee_name or '미지정'})",
    )


def overdue(db):
    today = datetime.now(KST).date()
    return open_tasks(db, "지연 업무", Task.due_date < today)


def events(db, title, days):
    query = (
        select(Event)
        .where(
            Event.is_active,
            Event.end_at >= day_start(),
            Event.start_at < day_start(days),
        )
        .order_by(Event.start_at)
    )
    return section(
        db, title, query,
        lambda e: f"{e.start_at.astimezone(KST):%m/%d %H:%M} {e.title}",
    )


def deliveries(db):
    today = datetime.now(KST).date()
    pending = ("scheduled", "preparing")
    open_inspection = ("scheduled", "in_progress", "reinspect")
    base = (Delivery.is_active,)

    delayed = (
        select(Delivery)
        .where(*base, Delivery.status.in_(pending), Delivery.scheduled_date < today)
        .order_by(Delivery.scheduled_date)
    )
    upcoming = (
        select(Delivery)
        .where(
            *base,
            Delivery.status.in_(pending),
            Delivery.scheduled_date >= today,
            Delivery.scheduled_date <= today + timedelta(days=7),
        )
        .order_by(Delivery.scheduled_date)
    )
    waiting = (
        select(Delivery)
        .where(
            *base,
            Delivery.status == "delivered",
            Delivery.inspection_status.in_(open_inspection),
        )
        .order_by(Delivery.inspection_scheduled_date.asc().nulls_last())
    )

    def line(d):
        return f"{d.title} (예정 {d.scheduled_date}, 고객사 {d.customer_name or '없음'})"

    return "\n\n".join(
        [
            section(db, "납품 지연", delayed, line),
            section(db, "앞으로 7일 납품", upcoming, line),
            section(db, "검수 대기", waiting, line),
        ]
    )


def receivables(db):
    data = settlement_counts(db, datetime.now(KST).date())
    return (
        f"미수금 잔액 {data['receivable_outstanding']:,}원\n"
        f"기한이 지난 미수금 {data['receivable_overdue_count']}건 "
        f"({data['receivable_overdue_amount']:,}원)\n"
        f"미지급금 잔액 {data['payable_outstanding']:,}원"
    )


def business(db):
    now = datetime.now(KST).date()
    data = build_summary(db, now.year, "actual")
    month = data.months[now.month - 1]
    lines = [f"[{data.mode_label}] {data.year}년 · {data.basis} · 기준일 {data.as_of}"]
    if not data.has_data:
        lines.append("입력된 거래·매출 데이터가 없습니다.")
        return "\n".join(lines)
    lines += [
        f"연 매출 {money(data.annual.revenue)} (목표 {money(data.annual.revenue_target)}, "
        f"달성률 {percent(data.annual.revenue_rate)})",
        f"{now.month}월 매출 {money(month.revenue)} (월 목표 {money(month.revenue_target)}, "
        f"달성률 {percent(month.revenue_rate)})",
        f"연 수주 {money(data.annual.orders)} · 연 매출총이익 {money(data.annual.gross_profit)}",
        f"수주잔고 {money(data.backlog)} ({data.backlog_count}건)",
    ]
    return "\n".join(lines)


def recurring(db):
    today = datetime.now(KST).date()
    due = RecurringOccurrence.due_date

    def query(*conditions):
        return (
            select(RecurringOccurrence)
            .join(RecurringTask, RecurringTask.id == RecurringOccurrence.task_id)
            .where(
                RecurringOccurrence.status == "pending",
                RecurringTask.status == "active",
                *conditions,
            )
            .order_by(due)
        )

    def line(item):
        return f"{item.task_title} (예정 {item.due_date}, 담당 {item.assignee_name or '미지정'})"

    return "\n\n".join(
        [
            section(db, "정기 업무 지연", query(due < today), line),
            section(db, "오늘 마감", query(due == today), line),
            section(db, "앞으로 7일", query(due > today, due <= today + timedelta(days=7)), line),
        ]
    )


def projects(db):
    query = (
        select(Project)
        .where(Project.is_active, Project.status == "active")
        .order_by(Project.due_date.asc().nulls_last(), Project.id)
    )
    return section(
        db, "진행 중 프로젝트", query,
        lambda p: f"{p.name} (고객사 {p.customer_name or '없음'}, "
        f"마감 {p.due_date or '없음'})",
    )


def unanswered(db, user):
    query = (
        select(Email)
        .where(
            Email.owner_id == user.id,
            Email.source == source_name(),
            Email.needs_reply,
        )
        .order_by(Email.received_at.desc().nulls_last())
    )
    return section(
        db, "미회신 메일", query,
        lambda m: f"{m.subject} ({m.sender_name or m.sender_address})",
    )


def quotes(db, title, since):
    query = (
        select(Document)
        .where(
            Document.is_active,
            Document.kind == "quote",
            Document.status == "issued",
            Document.issue_date >= since,
        )
        .order_by(Document.issue_date.desc(), Document.id.desc())
    )
    subquery = query.subquery()
    total = db.scalar(select(func.coalesce(func.sum(subquery.c.total_amount), 0)))
    listing = section(
        db, title, query,
        lambda d: f"{d.number} {d.customer_name} {d.total_amount:,}원",
    )
    return f"{listing}\n발행 견적 합계: {total:,}원"


def customer_info(db, customer):
    project_query = select(Project).where(
        Project.is_active, Project.customer_id == customer.id
    )
    header = (
        f"{customer.name}\n담당자: {customer.contact_name or '-'} / "
        f"전화: {customer.phone or '-'}"
    )
    listing = section(
        db, "프로젝트", project_query.order_by(Project.id),
        lambda p: p.name,
    )
    return f"{header}\n{listing}"


def answer(db: Session, user: User, question: str) -> str:
    text = question.lower()
    customers = db.scalars(select(Customer).where(Customer.is_active)).all()
    matches = [c for c in customers if c.name.lower() in text]
    if matches:
        return customer_info(db, max(matches, key=lambda c: len(c.name)))
    if "지연" in text:
        return overdue(db)
    if "일정" in text:
        if "이번 주" in text or "이번주" in text:
            return events(db, "앞으로 7일 일정", 7)
        return events(db, "오늘 일정", 1)
    if "미수" in text or "미지급" in text or "정산" in text:
        if user.role == "staff":
            return "미수금·정산 정보는 관리자·임원만 조회할 수 있습니다."
        return receivables(db)
    if "납품" in text or "검수" in text:
        return deliveries(db)
    if "정기" in text or "점검" in text:
        return recurring(db)
    if "프로젝트" in text:
        return projects(db)
    if "회신" in text or "메일" in text:
        return unanswered(db, user)
    if any(word in text for word in ("매출", "수주", "경영", "달성", "목표")):
        if user.role == "staff":
            return "경영 실적은 관리자·임원만 조회할 수 있습니다."
        return business(db)
    if "견적" in text:
        first = datetime.now(KST).date().replace(day=1)
        return quotes(db, "이번 달 발행 견적", first)
    if "결재" in text:
        query = select(Approval).where(
            Approval.status == "pending", Approval.approver_id == user.id
        ).order_by(Approval.id)
        return section(db, "내 결재 대기", query, lambda a: f"#{a.id} {a.title}")
    if "업무" in text:
        return open_tasks(db, "내 미완료 업무", Task.assignee_id == user.id)
    return HELP


@router.post("/chat", response_model=Text)
def chat(
    data: Question,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    text = answer(db, user, data.question)
    audit(db, "chat", request, user_id=user.id, email=user.email)
    db.commit()
    return Text(text=text)


@router.get("/reports/weekly", response_model=Text)
def weekly_report(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    today = datetime.now(KST).date()
    since = today - timedelta(days=6)
    done = (
        select(Task)
        .where(
            Task.is_active,
            Task.status == "done",
            Task.updated_at >= day_start(-6),
        )
        .order_by(Task.updated_at.desc())
    )
    parts = [
        f"주간 업무 보고 ({since} ~ {today})",
        section(db, "완료 업무 (최근 수정 기준)", done, lambda t: t.title),
        overdue(db),
        projects(db),
        quotes(db, "최근 7일 발행 견적", since),
        events(db, "앞으로 7일 일정", 7),
        unanswered(db, user),
    ]
    return Text(text="\n\n".join(parts))