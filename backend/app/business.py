import os
from datetime import date, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session

from app.auth import audit, get_db, require_roles
from app.dashboard import settlement_counts
from app.models import KST, Customer, Deal, DealRevenue, Project, Target, User
from app.work import check_reference, find, save

router = APIRouter(prefix="/api/business", tags=["business"])
manager = require_roles("admin", "executive")
admin_only = require_roles("admin")
MONEY = 10**13
Mode = Literal["actual", "demo"]
BASIS = "공급가액(부가세 제외) 기준"
MODE_LABEL = {"actual": "실제 실적", "demo": "DEMO 실적 (실제 경영 실적이 아닙니다)"}
METRICS = ("revenue", "orders", "gross_profit")


def today() -> date:
    return datetime.now(KST).date()


def default_demo() -> bool:
    return os.getenv("POSTGRES_DB", "").endswith("_demo")


class RevenueIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    rev_date: date
    amount: int = Field(gt=0, le=MONEY)
    cost_amount: int = Field(default=0, ge=0, le=MONEY)
    note: str | None = Field(default=None, max_length=500)

    @field_validator("note")
    @classmethod
    def empty_to_none(cls, value):
        return value or None


class RevenueOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    rev_date: date
    amount: int
    cost_amount: int
    note: str | None


class DealIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    customer_id: int
    project_id: int | None = None
    status: Literal["pipeline", "ordered"]
    reference_size: int | None = Field(default=None, ge=0, le=MONEY)
    participation_amount: int | None = Field(default=None, ge=0, le=MONEY)
    order_amount: int | None = Field(default=None, gt=0, le=MONEY)
    order_date: date | None = None
    memo: str | None = Field(default=None, max_length=2000)
    is_demo: bool | None = None

    @field_validator("memo")
    @classmethod
    def empty_to_none(cls, value):
        return value or None

    @model_validator(mode="after")
    def check_status(self):
        if self.status == "ordered" and (self.order_amount is None or self.order_date is None):
            raise ValueError("수주 건에는 수주금액과 수주일이 필요합니다.")
        if self.status == "pipeline" and (self.order_amount is not None or self.order_date is not None):
            raise ValueError("수주 전 건에는 수주금액·수주일을 입력하지 않습니다.")
        return self


class DealOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    customer_id: int | None
    customer_name: str
    project_id: int | None
    project_name: str | None
    status: str
    reference_size: int | None
    participation_amount: int | None
    order_amount: int | None
    order_date: date | None
    memo: str | None
    is_demo: bool
    revenue_total: int
    cost_total: int
    gross_profit: int
    margin: float | None
    backlog: int | None
    revenues: list[RevenueOut]


class TargetItem(BaseModel):
    period_type: Literal["year", "quarter", "month"]
    period: int
    metric: Literal["revenue", "orders", "gross_profit"]
    amount: int | None = Field(default=None, ge=0, le=10**14)

    @model_validator(mode="after")
    def check_period(self):
        limit = {"year": (0, 0), "quarter": (1, 4), "month": (1, 12)}[self.period_type]
        if not limit[0] <= self.period <= limit[1]:
            raise ValueError("기간 번호가 올바르지 않습니다.")
        return self


class TargetsIn(BaseModel):
    items: list[TargetItem] = Field(max_length=100)


class TargetOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    year: int
    period_type: str
    period: int
    metric: str
    amount: int


class Period(BaseModel):
    label: str
    revenue_target: int | None
    revenue: int
    revenue_rate: float | None
    order_target: int | None
    orders: int
    order_rate: float | None
    gross_profit_target: int | None
    gross_profit: int
    gross_profit_rate: float | None


class CustomerRow(BaseModel):
    name: str
    orders: int
    revenue: int
    gross_profit: int


class Reference(BaseModel):
    pipeline_count: int
    reference_size_total: int
    participation_total: int
    note: str


class Summary(BaseModel):
    year: int
    mode: str
    mode_label: str
    as_of: date
    basis: str
    source: str
    has_data: bool
    annual: Period
    quarters: list[Period]
    months: list[Period]
    backlog: int
    backlog_count: int
    by_customer: list[CustomerRow]
    reference: Reference


class Text(BaseModel):
    text: str


def rate(actual: int, target: int | None) -> float | None:
    return round(actual / target * 100, 1) if target else None


def find_deal(db: Session, deal_id: int, lock=False) -> Deal:
    deal = db.get(Deal, deal_id, with_for_update=lock)
    if deal is None or not deal.is_active:
        raise HTTPException(status_code=404, detail="거래를 찾을 수 없습니다.")
    return deal


def apply_deal(db: Session, deal: Deal, data: DealIn):
    customer = db.get(Customer, data.customer_id)
    if customer is None or (not customer.is_active and customer.id != deal.customer_id):
        raise HTTPException(status_code=422, detail="고객사를 확인하세요.")
    check_reference(db, Project, data.project_id, deal.project_id)
    if data.order_date is not None and data.order_date > today():
        raise HTTPException(status_code=422, detail="수주일에는 미래 날짜를 입력할 수 없습니다.")
    if deal.id is not None:
        if deal.status == "ordered" and data.status == "pipeline":
            raise HTTPException(
                status_code=409, detail="수주 건은 수주 전으로 되돌릴 수 없습니다. 취소하세요."
            )
        if data.order_amount is not None and data.order_amount < deal.revenue_total:
            raise HTTPException(
                status_code=409,
                detail=f"기록된 매출({deal.revenue_total:,}원)보다 작게 바꿀 수 없습니다.",
            )
        earliest = min((r.rev_date for r in deal.revenues), default=None)
        if data.order_date and earliest and earliest < data.order_date:
            raise HTTPException(status_code=409, detail="기록된 매출일보다 늦은 수주일은 쓸 수 없습니다.")
    deal.title, deal.customer_id, deal.customer_name = data.title, customer.id, customer.name
    deal.project_id, deal.status = data.project_id, data.status
    deal.reference_size, deal.participation_amount = data.reference_size, data.participation_amount
    deal.order_amount, deal.order_date, deal.memo = data.order_amount, data.order_date, data.memo


def check_revenue(deal: Deal, data: RevenueIn, others: int):
    if deal.status != "ordered":
        raise HTTPException(status_code=409, detail="수주 완료된 거래에만 매출을 기록할 수 있습니다.")
    if data.rev_date > today():
        raise HTTPException(status_code=422, detail="매출일에는 미래 날짜를 입력할 수 없습니다.")
    if data.rev_date < deal.order_date:
        raise HTTPException(status_code=422, detail="매출일이 수주일보다 앞설 수 없습니다.")
    if others + data.amount > deal.order_amount:
        raise HTTPException(
            status_code=409,
            detail=f"매출 합계가 수주금액({deal.order_amount:,}원)을 넘습니다. 현재 {others:,}원이 기록되어 있습니다.",
        )


@router.get("/deals", response_model=list[DealOut])
def list_deals(
    mode: Mode = "actual",
    status: Literal["pipeline", "ordered", "cancelled"] | None = None,
    customer_id: int | None = None,
    year: int | None = Query(default=None, ge=2000, le=2100),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    query = select(Deal).where(Deal.is_active, Deal.is_demo == (mode == "demo"))
    if status:
        query = query.where(Deal.status == status)
    if customer_id is not None:
        query = query.where(Deal.customer_id == customer_id)
    if year is not None:
        query = query.where(extract("year", Deal.order_date) == year)
    query = query.order_by(Deal.order_date.desc().nulls_last(), Deal.id.desc())
    return db.scalars(query.limit(limit).offset(offset)).all()


@router.post("/deals", response_model=DealOut, status_code=201)
def create_deal(
    data: DealIn, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    deal = Deal(created_by=user.id, is_active=True)
    apply_deal(db, deal, data)
    deal.is_demo = default_demo() if data.is_demo is None else data.is_demo
    db.add(deal)
    return save(db, deal, DealOut, "deal", "create", request, user)


@router.put("/deals/{deal_id}", response_model=DealOut)
def update_deal(
    deal_id: int, data: DealIn, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    deal = find_deal(db, deal_id, lock=True)
    if deal.status == "cancelled":
        raise HTTPException(status_code=409, detail="취소된 거래는 수정할 수 없습니다.")
    apply_deal(db, deal, data)  # 실적/DEMO 구분은 만든 뒤 바꿀 수 없음
    return save(db, deal, DealOut, "deal", "update", request, user)


@router.post("/deals/{deal_id}/cancel", response_model=DealOut)
def cancel_deal(
    deal_id: int, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    deal = find_deal(db, deal_id, lock=True)
    if deal.status == "cancelled":
        raise HTTPException(status_code=409, detail="이미 취소되었습니다.")
    if deal.revenue_total > 0:
        raise HTTPException(
            status_code=409, detail="매출이 기록된 거래는 취소할 수 없습니다. 매출 기록을 먼저 삭제하세요."
        )
    deal.status = "cancelled"
    return save(db, deal, DealOut, "deal", "cancel", request, user)


@router.post("/deals/{deal_id}/revenues", response_model=DealOut, status_code=201)
def add_revenue(
    deal_id: int, data: RevenueIn, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    deal = find_deal(db, deal_id, lock=True)
    check_revenue(deal, data, deal.revenue_total)
    deal.entries.append(
        DealRevenue(
            rev_date=data.rev_date, amount=data.amount, cost_amount=data.cost_amount,
            note=data.note, is_active=True, created_by=user.id,
        )
    )
    return save(db, deal, DealOut, "deal", "revenue", request, user)


@router.delete("/revenues/{revenue_id}", response_model=DealOut)
def delete_revenue(
    revenue_id: int, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    revenue = find(db, DealRevenue, revenue_id)
    deal = find_deal(db, revenue.deal_id, lock=True)
    revenue.is_active = False
    return save(db, deal, DealOut, "deal", "revenue_delete", request, user)


@router.get("/targets", response_model=list[TargetOut])
def list_targets(
    year: int = Query(ge=2000, le=2100),
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    query = select(Target).where(Target.year == year)
    return db.scalars(query.order_by(Target.period_type, Target.period, Target.metric)).all()


@router.put("/targets/{year}", response_model=list[TargetOut])
def save_targets(
    data: TargetsIn, request: Request,
    year: int = Path(ge=2000, le=2100),
    user: User = Depends(admin_only), db: Session = Depends(get_db),
):
    for item in data.items:
        existing = db.scalar(
            select(Target).where(
                Target.year == year, Target.period_type == item.period_type,
                Target.period == item.period, Target.metric == item.metric,
            )
        )
        if item.amount is None:
            if existing:
                db.delete(existing)
        elif existing:
            existing.amount, existing.updated_by = item.amount, user.id
        else:
            db.add(
                Target(
                    year=year, period_type=item.period_type, period=item.period,
                    metric=item.metric, amount=item.amount, updated_by=user.id,
                )
            )
    audit(
        db, "targets_update", request, user_id=user.id, email=user.email,
        target_type="targets", target_id=year,
    )
    db.commit()
    return list_targets(year, user, db)


def build_summary(db: Session, year: int, mode: str) -> Summary:
    demo = mode == "demo"
    month_of_order = extract("month", Deal.order_date)
    orders = {
        int(m): int(total)
        for m, total in db.execute(
            select(month_of_order, func.coalesce(func.sum(Deal.order_amount), 0))
            .where(
                Deal.is_active, Deal.is_demo == demo, Deal.status == "ordered",
                extract("year", Deal.order_date) == year,
            )
            .group_by(month_of_order)
        )
    }
    month_of_revenue = extract("month", DealRevenue.rev_date)
    revenue, cost = {}, {}
    revenue_rows = db.execute(
        select(
            month_of_revenue,
            func.coalesce(func.sum(DealRevenue.amount), 0),
            func.coalesce(func.sum(DealRevenue.cost_amount), 0),
        )
        .join(Deal, Deal.id == DealRevenue.deal_id)
        .where(
            DealRevenue.is_active, Deal.is_active, Deal.is_demo == demo,
            Deal.status == "ordered", extract("year", DealRevenue.rev_date) == year,
        )
        .group_by(month_of_revenue)
    ).all()
    for m, amount, cost_amount in revenue_rows:
        revenue[int(m)], cost[int(m)] = int(amount), int(cost_amount)

    targets = {
        (t.period_type, t.period, t.metric): t.amount
        for t in db.scalars(select(Target).where(Target.year == year))
    }

    def target_of(period_type, period, metric, months):
        stored = targets.get((period_type, period, metric))
        if stored is not None or period_type == "month":
            return stored
        children = [targets.get(("month", m, metric)) for m in months]
        children = [c for c in children if c is not None]
        return sum(children) if children else None

    def period(label, period_type, number, months):
        sold = sum(orders.get(m, 0) for m in months)
        earned = sum(revenue.get(m, 0) for m in months)
        profit = earned - sum(cost.get(m, 0) for m in months)
        goals = {
            metric: target_of(period_type, number, metric, months) for metric in METRICS
        }
        return Period(
            label=label,
            revenue_target=goals["revenue"], revenue=earned, revenue_rate=rate(earned, goals["revenue"]),
            order_target=goals["orders"], orders=sold, order_rate=rate(sold, goals["orders"]),
            gross_profit_target=goals["gross_profit"], gross_profit=profit,
            gross_profit_rate=rate(profit, goals["gross_profit"]),
        )

    customers = {}
    for name, total in db.execute(
        select(Deal.customer_name, func.coalesce(func.sum(Deal.order_amount), 0))
        .where(
            Deal.is_active, Deal.is_demo == demo, Deal.status == "ordered",
            extract("year", Deal.order_date) == year,
        )
        .group_by(Deal.customer_name)
    ):
        customers.setdefault(name, [0, 0, 0])[0] = int(total)
    for name, amount, cost_amount in db.execute(
        select(
            Deal.customer_name,
            func.coalesce(func.sum(DealRevenue.amount), 0),
            func.coalesce(func.sum(DealRevenue.cost_amount), 0),
        )
        .join(Deal, Deal.id == DealRevenue.deal_id)
        .where(
            DealRevenue.is_active, Deal.is_active, Deal.is_demo == demo,
            Deal.status == "ordered", extract("year", DealRevenue.rev_date) == year,
        )
        .group_by(Deal.customer_name)
    ):
        row = customers.setdefault(name, [0, 0, 0])
        row[1], row[2] = int(amount), int(amount) - int(cost_amount)
    top = sorted(customers.items(), key=lambda item: item[1][1] + item[1][0], reverse=True)[:10]

    ordered = db.scalars(
        select(Deal).where(Deal.is_active, Deal.is_demo == demo, Deal.status == "ordered")
    ).all()
    backlog_deals = [d for d in ordered if d.backlog and d.backlog > 0]
    pipeline = db.scalars(
        select(Deal).where(Deal.is_active, Deal.is_demo == demo, Deal.status == "pipeline")
    ).all()

    return Summary(
        year=year, mode=mode, mode_label=MODE_LABEL[mode], as_of=today(), basis=BASIS,
        source="거래·매출 기록 DB (취소 제외, 입력된 데이터 기준)",
        has_data=bool(orders or revenue),
        annual=period(f"{year}년", "year", 0, range(1, 13)),
        quarters=[
            period(f"{q}분기", "quarter", q, range(3 * q - 2, 3 * q + 1)) for q in range(1, 5)
        ],
        months=[period(f"{m}월", "month", m, [m]) for m in range(1, 13)],
        backlog=sum(d.backlog for d in backlog_deals),
        backlog_count=len(backlog_deals),
        by_customer=[
            CustomerRow(name=n, orders=v[0], revenue=v[1], gross_profit=v[2]) for n, v in top
        ],
        reference=Reference(
            pipeline_count=len(pipeline),
            reference_size_total=sum(d.reference_size or 0 for d in pipeline),
            participation_total=sum(d.participation_amount or 0 for d in pipeline),
            note="전체 프로젝트 규모와 ITNB 참여 금액은 참고 정보이며 수주·매출과 합산하지 않습니다.",
        ),
    )


@router.get("/summary", response_model=Summary)
def summary(
    year: int | None = Query(default=None, ge=2000, le=2100),
    mode: Mode = "actual",
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    return build_summary(db, year or today().year, mode)


def money(value: int | None) -> str:
    return "-" if value is None else f"{value:,}원"


def percent(value: float | None) -> str:
    return "목표 없음" if value is None else f"{value}%"


@router.get("/report", response_model=Text)
def report(
    year: int | None = Query(default=None, ge=2000, le=2100),
    month: int | None = Query(default=None, ge=1, le=12),
    mode: Mode = "actual",
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    now = today()
    year = year or now.year
    month = month or (now.month if year == now.year else 12)
    data = build_summary(db, year, mode)
    current = data.months[month - 1]
    so_far = data.months[:month]
    goals = [m.revenue_target for m in so_far if m.revenue_target is not None]
    ytd_target = sum(goals) if goals else None
    ytd_revenue = sum(m.revenue for m in so_far)
    ytd_orders = sum(m.orders for m in so_far)
    ytd_profit = sum(m.gross_profit for m in so_far)
    counts = settlement_counts(db, now)

    lines = [
        f"ITNB 월간 경영 보고 ({year}년 {month}월)",
        f"구분: {data.mode_label}",
        f"기준: {data.basis} · 기준일 {data.as_of}",
        f"출처: {data.source}",
        "",
    ]
    if not data.has_data:
        lines += ["입력된 거래·매출 데이터가 없습니다. 실적을 입력하면 이 보고서에 반영됩니다.", ""]
    lines += [
        "1. 매출",
        f"- {month}월: {money(current.revenue)} (월 목표 {money(current.revenue_target)}, 달성률 {percent(current.revenue_rate)})",
        f"- {month}월까지 누계: {money(ytd_revenue)} (누계 목표 {money(ytd_target)}, 달성률 {percent(rate(ytd_revenue, ytd_target))})",
        f"- 연 목표 {money(data.annual.revenue_target)} 대비 {percent(rate(ytd_revenue, data.annual.revenue_target))}",
        "",
        "2. 수주",
        f"- {month}월: {money(current.orders)} / 누계 {money(ytd_orders)}",
        f"- 수주잔고(수주금액 − 기록된 매출): {money(data.backlog)} ({data.backlog_count}건)",
        "",
        "3. 매출총이익",
        f"- {month}월: {money(current.gross_profit)} / 누계 {money(ytd_profit)}",
        "",
        "4. 고객사별 (연간 누계, 상위 5)",
    ]
    lines += [
        f"- {row.name}: 수주 {money(row.orders)}, 매출 {money(row.revenue)}, 매출총이익 {money(row.gross_profit)}"
        for row in data.by_customer[:5]
    ] or ["- 데이터 없음"]
    lines += [
        "",
        "5. 참고 (합산하지 않음)",
        f"- 수주 전 건 {data.reference.pipeline_count}개 · 전체 프로젝트 규모 합계 {money(data.reference.reference_size_total)}"
        f" · ITNB 참여 금액 합계 {money(data.reference.participation_total)}",
        f"- {data.reference.note}",
        "",
        "6. 미수금 (정산·입출금 데이터, 실적 구분과 별개)",
        f"- 미수금 잔액 {money(counts['receivable_outstanding'])}, 기한이 지난 미수금 {counts['receivable_overdue_count']}건",
    ]
    return Text(text="\n".join(lines))