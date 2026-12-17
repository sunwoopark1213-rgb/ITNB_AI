from datetime import date
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.orm import Session
from fastapi import Response
from app.documents import SUPPLIER
from app.order_output import build_order_excel, build_order_pdf

from app.auth import get_current_user, get_db
from app.dashboard import KST
from app.models import (
    Category,
    Customer,
    Document,
    Project,
    PurchaseOrder,
    PurchaseOrderItem,
    Supplier,
    User,
    purchase_order_categories as links,
)
from app.work import check_reference, save
from datetime import datetime

router = APIRouter(prefix="/api/purchase-orders", tags=["orders"])
Status = Literal[
    "draft", "pending", "ordered", "awaiting_delivery", "partial", "delivered",
    "cancelled",
]
TRANSITIONS = {
    "draft": {"pending", "cancelled"},
    "pending": {"draft", "ordered", "cancelled"},
    "ordered": {"awaiting_delivery", "partial", "delivered", "cancelled"},
    "awaiting_delivery": {"partial", "delivered", "cancelled"},
    "partial": {"delivered", "cancelled"},
    "delivered": set(),
    "cancelled": set(),
}
MANAGER_ONLY = {"ordered", "cancelled"}
MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"


class ItemIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, from_attributes=True)

    name: str = Field(min_length=1, max_length=200)
    spec: str | None = Field(default=None, max_length=200)
    quantity: int = Field(ge=1, le=10_000)
    unit_price: int = Field(ge=0, le=1_000_000_000)


class ItemOut(ItemIn):
    amount: int


class CategoryRef(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    group_name: str
    name: str


class OrderIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    order_date: date
    supplier_id: int
    customer_id: int | None = None
    project_id: int | None = None
    document_id: int | None = None
    tax_type: Literal["taxable", "zero"] = "taxable"
    is_urgent: bool = False
    delivery_date: date | None = None
    delivery_terms: str | None = Field(default=None, max_length=500)
    memo: str | None = Field(default=None, max_length=2000)
    category_ids: list[int] = Field(default_factory=list, max_length=20)
    items: list[ItemIn] = Field(min_length=1, max_length=100)

    @field_validator("delivery_terms", "memo")
    @classmethod
    def empty_to_none(cls, value):
        return value or None

    @model_validator(mode="after")
    def check_dates(self):
        if self.delivery_date and self.delivery_date < self.order_date:
            raise ValueError("납기가 발주일보다 빠를 수 없습니다.")
        return self


class OrderOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    number: str
    order_date: date
    supplier_id: int | None
    supplier_name: str
    customer_id: int | None
    customer_name: str | None
    project_id: int | None
    project_name: str | None
    document_id: int | None
    document_number: str | None
    tax_type: str
    status: str
    is_urgent: bool
    delivery_date: date | None
    delivery_terms: str | None
    supply_amount: int
    vat_amount: int
    total_amount: int
    memo: str | None
    categories: list[CategoryRef]
    items: list[ItemOut]


class StatusIn(BaseModel):
    status: Status


class FromQuote(BaseModel):
    supplier_id: int


class SummaryRow(BaseModel):
    label: str
    count: int
    total: int


class Summary(BaseModel):
    period: str
    source: str
    note: str
    order_count: int
    total_amount: int
    rows: list[SummaryRow]


def make_number(order: PurchaseOrder) -> str:
    return f"PO-{order.order_date:%Y%m%d}-{order.id:04d}"


def amounts(items, tax_type):
    supply = sum(item.quantity * item.unit_price for item in items)
    vat = supply // 10 if tax_type == "taxable" else 0
    return supply, vat, supply + vat


def check_supplier(db, supplier_id, current_id=None) -> Supplier:
    supplier = db.get(Supplier, supplier_id)
    if supplier is None or (not supplier.is_active and supplier.id != current_id):
        raise HTTPException(status_code=422, detail="공급사를 확인하세요.")
    return supplier


def apply_input(db: Session, order: PurchaseOrder, data: OrderIn):
    supplier = check_supplier(db, data.supplier_id, order.supplier_id)
    check_reference(db, Customer, data.customer_id, order.customer_id)
    check_reference(db, Project, data.project_id, order.project_id)
    check_reference(db, Document, data.document_id, order.document_id)

    current = {category.id for category in order.categories}
    categories = []
    for category_id in dict.fromkeys(data.category_ids):
        category = db.get(Category, category_id)
        if category is None or (not category.is_active and category_id not in current):
            raise HTTPException(status_code=422, detail="분류를 확인하세요.")
        categories.append(category)

    supply, vat, total = amounts(data.items, data.tax_type)
    order.order_date = data.order_date
    order.supplier_id = supplier.id
    order.supplier_name = supplier.name
    order.customer_id = data.customer_id
    order.project_id = data.project_id
    order.document_id = data.document_id
    order.tax_type = data.tax_type
    order.is_urgent = data.is_urgent
    order.delivery_date = data.delivery_date
    order.delivery_terms = data.delivery_terms
    order.memo = data.memo
    order.supply_amount, order.vat_amount, order.total_amount = supply, vat, total
    order.categories = categories
    order.items = [PurchaseOrderItem(**item.model_dump()) for item in data.items]


def find_locked(db: Session, order_id: int) -> PurchaseOrder:
    order = db.get(PurchaseOrder, order_id, with_for_update=True)
    if order is None:
        raise HTTPException(status_code=404, detail="발주서를 찾을 수 없습니다.")
    return order


def month_range(month: str):
    year, number = map(int, month.split("-"))
    start = date(year, number, 1)
    end = date(year + (number == 12), number % 12 + 1, 1)
    return start, end


@router.get("", response_model=list[OrderOut])
def list_orders(
    status: Status | None = None,
    supplier_id: int | None = None,
    customer_id: int | None = None,
    project_id: int | None = None,
    category_id: int | None = None,
    is_urgent: bool | None = None,
    month: str | None = Query(default=None, pattern=MONTH),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(PurchaseOrder)
    if status:
        query = query.where(PurchaseOrder.status == status)
    if supplier_id is not None:
        query = query.where(PurchaseOrder.supplier_id == supplier_id)
    if customer_id is not None:
        query = query.where(PurchaseOrder.customer_id == customer_id)
    if project_id is not None:
        query = query.where(PurchaseOrder.project_id == project_id)
    if category_id is not None:
        query = query.where(PurchaseOrder.categories.any(Category.id == category_id))
    if is_urgent is not None:
        query = query.where(PurchaseOrder.is_urgent == is_urgent)
    if month:
        start, end = month_range(month)
        query = query.where(
            PurchaseOrder.order_date >= start, PurchaseOrder.order_date < end
        )
    query = query.order_by(PurchaseOrder.order_date.desc(), PurchaseOrder.id.desc())
    return db.scalars(query.limit(limit).offset(offset)).all()


@router.get("/summary", response_model=Summary)
def summary(
    month: str | None = Query(default=None, pattern=MONTH),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    conditions = [PurchaseOrder.status != "cancelled"]
    if month:
        start, end = month_range(month)
        conditions += [PurchaseOrder.order_date >= start, PurchaseOrder.order_date < end]

    rows = db.execute(
        select(
            Category.group_name,
            Category.name,
            func.count(PurchaseOrder.id),
            func.coalesce(func.sum(PurchaseOrder.total_amount), 0),
        )
        .select_from(PurchaseOrder)
        .join(links, links.c.order_id == PurchaseOrder.id)
        .join(Category, Category.id == links.c.category_id)
        .where(*conditions)
        .group_by(Category.group_name, Category.name)
        .order_by(Category.group_name, Category.name)
    ).all()
    result = [SummaryRow(label=f"{g} / {n}", count=c, total=t) for g, n, c, t in rows]

    none_count, none_total = db.execute(
        select(func.count(), func.coalesce(func.sum(PurchaseOrder.total_amount), 0))
        .where(*conditions, ~PurchaseOrder.categories.any())
    ).one()
    if none_count:
        result.append(SummaryRow(label="(분류 없음)", count=none_count, total=none_total))

    all_count, all_total = db.execute(
        select(func.count(), func.coalesce(func.sum(PurchaseOrder.total_amount), 0))
        .where(*conditions)
    ).one()
    return Summary(
        period=month or "전체 기간",
        source="발주서 DB (취소 제외)",
        note="한 발주서에 분류가 여러 개면 각 분류에 중복 집계됩니다.",
        order_count=all_count,
        total_amount=all_total,
        rows=result,
    )


@router.get("/{order_id}", response_model=OrderOut)
def get_order(
    order_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = db.get(PurchaseOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="발주서를 찾을 수 없습니다.")
    return order


@router.post("", response_model=OrderOut, status_code=201)
def create_order(
    data: OrderIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = PurchaseOrder(status="draft", created_by=user.id)
    apply_input(db, order, data)
    db.add(order)
    db.flush()
    order.number = make_number(order)
    return save(db, order, OrderOut, "purchase_order", "create", request, user)


@router.post("/from-quote/{document_id}", response_model=OrderOut, status_code=201)
def create_from_quote(
    document_id: int,
    data: FromQuote,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    quote = db.get(Document, document_id)
    if quote is None or not quote.is_active:
        raise HTTPException(status_code=404, detail="견적서를 찾을 수 없습니다.")
    if quote.kind != "quote" or quote.status != "issued":
        raise HTTPException(status_code=409, detail="발행된 견적서만 가능합니다.")
    supplier = check_supplier(db, data.supplier_id)

    # 견적 단가는 판매가이므로 가져오지 않고 0으로 둠
    items = [
        PurchaseOrderItem(
            name=item.name, spec=item.spec, quantity=item.quantity, unit_price=0
        )
        for item in quote.items
    ]
    order = PurchaseOrder(
        status="draft",
        created_by=user.id,
        order_date=datetime.now(KST).date(),
        supplier_id=supplier.id,
        supplier_name=supplier.name,
        customer_id=quote.customer_id,
        document_id=quote.id,
        tax_type=quote.tax_type,
        is_urgent=False,
        supply_amount=0,
        vat_amount=0,
        total_amount=0,
        items=items,
    )
    db.add(order)
    db.flush()
    order.number = make_number(order)
    return save(db, order, OrderOut, "purchase_order", "create", request, user)


@router.put("/{order_id}", response_model=OrderOut)
def update_order(
    order_id: int,
    data: OrderIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = find_locked(db, order_id)
    if order.status != "draft":
        raise HTTPException(status_code=409, detail="작성 중일 때만 수정할 수 있습니다.")
    apply_input(db, order, data)
    order.number = make_number(order)
    return save(db, order, OrderOut, "purchase_order", "update", request, user)


@router.post("/{order_id}/status", response_model=OrderOut)
def change_status(
    order_id: int,
    data: StatusIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = find_locked(db, order_id)
    if data.status not in TRANSITIONS[order.status]:
        raise HTTPException(status_code=409, detail="이 상태로 바꿀 수 없습니다.")
    if data.status in MANAGER_ONLY and user.role not in ("admin", "executive"):
        raise HTTPException(status_code=403, detail="권한이 없습니다.")
    if data.status == "pending" and any(i.unit_price == 0 for i in order.items):
        raise HTTPException(status_code=422, detail="단가가 0인 품목이 있습니다.")
    order.status = data.status
    return save(db, order, OrderOut, "purchase_order", "status", request, user)



def download(order_id, db, build, media_type, extension):
    order = db.get(PurchaseOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="발주서를 찾을 수 없습니다.")
    return Response(
        content=build(order, SUPPLIER),
        media_type=media_type,
        headers={
            "Content-Disposition": f'attachment; filename="{order.number}.{extension}"'
        },
    )


@router.get("/{order_id}/excel")
def download_excel(
    order_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    xlsx = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    return download(order_id, db, build_order_excel, xlsx, "xlsx")


@router.get("/{order_id}/pdf")
def download_pdf(
    order_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return download(order_id, db, build_order_pdf, "application/pdf", "pdf")