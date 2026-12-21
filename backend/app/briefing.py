from datetime import datetime, time, timedelta

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import notify
from app.auth import audit, get_current_user, get_db, require_roles
from app.business import build_summary
from app.dashboard import (
    KST,
    count,
    delivery_counts,
    recurring_counts,
    settlement_counts,
)
from app.models import Event, Project, Task, User

router = APIRouter(prefix="/api/briefing", tags=["briefing"])


class Briefing(BaseModel):
    text: str
    slack_enabled: bool


def build_briefing(db: Session) -> str:
    today = datetime.now(KST).date()
    start = datetime.combine(today, time.min, tzinfo=KST)
    overdue = (Task.is_active, Task.status != "done", Task.due_date < today)
    ids = db.scalars(select(Task.id).where(*overdue).order_by(Task.due_date)).all()
    numbers = ", ".join(f"#{i}" for i in ids[:10])
    events = count(
        db,
        Event,
        Event.start_at < start + timedelta(days=1),
        Event.end_at >= start,
    )
    deliveries = delivery_counts(db, today)
    receivables = settlement_counts(db, today)
    recurring = recurring_counts(db, today)
    summary = build_summary(db, today.year, "actual")
    month_row = summary.months[today.month - 1]
    if not summary.has_data:
        business_line = "경영 실적: 입력된 데이터 없음"
    elif month_row.revenue_rate is None:
        business_line = "월 매출 달성률: 월 목표 미설정"
    else:
        business_line = f"월 매출 달성률: {month_row.revenue_rate}% (실제 실적 기준)"
    return "\n".join(
        [
            f"[DEMO] ITNB 일일 브리핑 ({today})",
            f"오늘 일정: {events}건",
            f"진행 중 프로젝트: {count(db, Project, Project.status == 'active')}건",
            f"미완료 업무: {count(db, Task, Task.status != 'done')}건",
            f"지연 업무: {len(ids)}건" + (f" ({numbers})" if numbers else ""),
            f"납품 예정(7일): {deliveries['upcoming_deliveries']}건",
            f"납품 지연: {deliveries['delayed_deliveries']}건",
            f"검수 대기: {deliveries['pending_inspections']}건 "
            f"(지연 {deliveries['overdue_inspections']}건)",
            f"미수금 연체: {receivables['receivable_overdue_count']}건",
            f"정기 업무: 오늘 {recurring['recurring_today']}건, "
            f"7일 내 {recurring['recurring_upcoming']}건, 지연 {recurring['recurring_overdue']}건",
            business_line,
        ]
    )


@router.get("", response_model=Briefing)
def preview(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    return Briefing(text=build_briefing(db), slack_enabled=notify.enabled())


@router.post("/send")
def send(
    request: Request,
    user: User = Depends(require_roles("admin", "executive")),
    db: Session = Depends(get_db),
):
    if not notify.enabled():
        raise HTTPException(status_code=409, detail="Slack이 꺼져 있습니다.")
    if not notify.send_slack(build_briefing(db)):
        raise HTTPException(status_code=502, detail="Slack 전송에 실패했습니다.")
    audit(db, "briefing_send", request, user_id=user.id, email=user.email)
    db.commit()
    return {"status": "ok"}