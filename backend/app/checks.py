from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session
from datetime import datetime

from app.auth import get_current_user, get_db, require_roles
from app.models import KST, Attachment, Delivery, Document, Product, PurchaseOrder, User
from app.work import find, save
from app.orders import amounts

router = APIRouter(prefix="/api", tags=["checks"])
manager = require_roles("admin", "executive")


class ProductIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=200)
    spec: str = Field(default="", max_length=200)
    unit_price: int = Field(ge=0, le=1_000_000_000)

    @field_validator("spec", mode="before")
    @classmethod
    def none_to_empty(cls, value):
        return value or ""


class ProductOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    spec: str
    unit_price: int


class Issue(BaseModel):
    level: Literal["error", "warning", "info"]
    message: str


class CheckResult(BaseModel):
    ok: bool
    issues: list[Issue]


def result(issues):
    # 안내(info)만 있으면 이상 없음으로 봄
    return CheckResult(
        ok=all(issue.level == "info" for issue in issues), issues=issues
    )


def same_product(db: Session, data: ProductIn):
    return db.scalar(
        select(Product).where(Product.name == data.name, Product.spec == data.spec)
    )


def duplicate():
    return HTTPException(status_code=409, detail="이미 있는 품목입니다.")


@router.get("/products", response_model=list[ProductOut])
def list_products(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Product).where(Product.is_active)
    query = query.order_by(Product.name, Product.spec).limit(limit).offset(offset)
    return db.scalars(query).all()


@router.post("/products", response_model=ProductOut, status_code=201)
def create_product(
    data: ProductIn,
    request: Request,
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    product = same_product(db, data)
    if product and product.is_active:
        raise duplicate()
    if product:  # 삭제했던 품목은 다시 사용
        product.is_active = True
        product.unit_price = data.unit_price
    else:
        product = Product(**data.model_dump())
        db.add(product)
    return save(db, product, ProductOut, "product", "create", request, user)


@router.put("/products/{product_id}", response_model=ProductOut)
def update_product(
    product_id: int,
    data: ProductIn,
    request: Request,
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    product = find(db, Product, product_id)
    other = same_product(db, data)
    if other and other.id != product.id:
        raise duplicate()
    for key, value in data.model_dump().items():
        setattr(product, key, value)
    return save(db, product, ProductOut, "product", "update", request, user)


@router.delete("/products/{product_id}", status_code=204)
def delete_product(
    product_id: int,
    request: Request,
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    product = find(db, Product, product_id)
    product.is_active = False
    save(db, product, ProductOut, "product", "delete", request, user)
    return Response(status_code=204)


@router.get("/checks/documents/{document_id}", response_model=CheckResult)
def check_document(
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    document = find(db, Document, document_id)
    issues = []
    supply = sum(item.amount for item in document.items)
    vat = supply // 10 if document.tax_type == "taxable" else 0

    if document.supply_amount != supply:
        issues.append(Issue(level="error", message="공급가액이 품목 합계와 다릅니다."))
    if document.vat_amount != vat:
        issues.append(Issue(level="error", message=f"부가세는 {vat:,}원이어야 합니다."))
    if document.total_amount != document.supply_amount + document.vat_amount:
        issues.append(Issue(level="error", message="합계 금액이 다릅니다."))

    for item in document.items:
        product = db.scalar(
            select(Product).where(
                Product.is_active,
                Product.name == item.name,
                Product.spec == (item.spec or ""),
            )
        )
        label = f"{item.name} {item.spec or ''}".strip()
        if product is None:
            issues.append(
                Issue(level="warning", message=f"{label}: 단가표에 없습니다.")
            )
        elif product.unit_price != item.unit_price:
            issues.append(
                Issue(
                    level="warning",
                    message=f"{label}: 단가 {item.unit_price:,}원 "
                    f"(기준 {product.unit_price:,}원)",
                )
            )
    return result(issues)


@router.get("/checks/files/{file_id}", response_model=CheckResult)
def check_invoice(
    file_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    invoice = find(db, Attachment, file_id)
    if invoice.category != "tax_invoice":
        raise HTTPException(status_code=422, detail="세금계산서가 아닙니다.")

    issues = []
    document = invoice.document
    zero_rated = document is not None and document.tax_type == "zero"
    expected = 0 if zero_rated else invoice.supply_amount // 10
    difference = abs(invoice.vat_amount - expected)

    if invoice.vat_amount == 0 and expected:
        issues.append(Issue(level="warning", message="영세율·면세인지 확인하세요."))
    elif difference == 1:
        issues.append(Issue(level="warning", message="부가세 1원 차이(원 단위 처리)."))
    elif difference:
        issues.append(
            Issue(level="error", message=f"부가세는 {expected:,}원이어야 합니다.")
        )

    if document is None:
        issues.append(Issue(level="warning", message="연결한 문서가 없습니다."))
    else:
        if document.supply_amount != invoice.supply_amount:
            issues.append(
                Issue(level="error", message="공급가액이 연결 문서와 다릅니다.")
            )
        if document.vat_amount != invoice.vat_amount:
            issues.append(
                Issue(level="error", message="부가세가 연결 문서와 다릅니다.")
            )
    return result(issues)



@router.get("/checks/orders/{order_id}", response_model=CheckResult)
def check_order(
    order_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    order = db.get(PurchaseOrder, order_id)
    if order is None:
        raise HTTPException(status_code=404, detail="발주서를 찾을 수 없습니다.")
    issues = []

    def error(message):
        issues.append(Issue(level="error", message=message))

    def warn(message):
        issues.append(Issue(level="warning", message=message))

    supply, vat, total = amounts(order.items, order.tax_type)
    if (order.supply_amount, order.vat_amount, order.total_amount) != (
        supply, vat, total,
    ):
        error("저장된 금액이 품목 합계와 다릅니다.")
    zero_price = sum(1 for item in order.items if item.unit_price == 0)
    if zero_price:
        warn(f"단가가 0인 품목이 {zero_price}개 있습니다.")
    if order.delivery_date is None:
        warn("납기가 비어 있습니다.")
    if not order.categories:
        warn("분류가 지정되지 않았습니다.")
    if order.supplier_id is None:
        warn("공급사 정보가 삭제되었습니다.")

    quote = order.document
    if quote is None:
        warn("연결된 견적서가 없습니다. (필수 서류 확인 필요)")
        return result(issues)

    if order.customer_id != quote.customer_id:
        error("고객사가 견적서와 다릅니다.")
    quote_items = {(i.name, i.spec or ""): i for i in quote.items}
    used = set()
    for item in order.items:
        key = (item.name, item.spec or "")
        label = f"{item.name} {item.spec or ''}".strip()
        match = quote_items.get(key)
        if match is None:
            warn(f"{label}: 견적서에 없는 품목입니다.")
            continue
        used.add(key)
        if item.quantity != match.quantity:
            warn(
                f"{label}: 수량 {item.quantity:,}개 "
                f"(견적서 {match.quantity:,}개)"
            )
        if item.unit_price > match.unit_price:
            warn(f"{label}: 매입 단가가 견적 단가보다 높습니다.")
    for key in quote_items.keys() - used:
        warn(f"{key[0]}: 견적서 품목이 발주서에 없습니다.")
    return result(issues)



@router.get("/checks/deliveries/{delivery_id}", response_model=CheckResult)
def check_delivery(
    delivery_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    delivery = find(db, Delivery, delivery_id)
    issues = []

    def warn(message):
        issues.append(Issue(level="warning", message=message))

    if delivery.status == "cancelled":
        warn("취소된 납품 건입니다.")
    if delivery.is_delayed:
        warn(f"납품 예정일({delivery.scheduled_date})이 지났습니다.")

    document = delivery.document
    if delivery.status in ("scheduled", "preparing"):
        preparing = []
        if document is None:
            preparing.append("납품서")
        if (
            delivery.inspection_status != "not_required"
            and delivery.inspection_file_id is None
        ):
            preparing.append("검수확인서")
        if preparing:
            issues.append(
                Issue(
                    level="info",
                    message="납품 완료 전에 준비할 서류: "
                    + ", ".join(preparing)
                    + " (아직 연결되지 않았습니다.)",
                )
            )

    if delivery.status == "delivered":
        if document is None:
            warn("필수 서류 누락: 납품서가 연결되지 않았습니다.")
        if delivery.inspection_status == "scheduled":
            warn("납품이 완료되었지만 검수가 시작되지 않았습니다.")
        if delivery.inspection_overdue:
            warn(f"검수 예정일({delivery.inspection_scheduled_date})이 지났습니다.")
        if delivery.inspection_status == "passed" and delivery.inspection_file_id is None:
            warn("필수 서류 누락: 검수확인서가 연결되지 않았습니다.")
        if delivery.inspection_status == "failed":
            warn("검수 불합격: 재검수 또는 조치가 필요합니다.")
            if not delivery.inspection_note:
                warn("불합격 사유가 입력되지 않았습니다.")
        if (
            delivery.inspection_status in ("scheduled", "in_progress", "reinspect", "failed")
            and delivery.inspection_file_id is None
        ):
            issues.append(
                Issue(level="info", message="검수가 끝나면 검수확인서를 연결해야 합니다.")
            )
        order = delivery.purchase_order
        if order is not None and order.status not in ("partial", "delivered"):
            warn("연결된 발주서가 납품 완료 상태가 아닙니다.")

    if document is not None:
        if document.status == "draft":
            warn("연결된 납품서가 아직 발행되지 않았습니다.")
        source = db.get(Document, document.source_id) if document.source_id else None
        if source is not None:
            if source.total_amount != document.total_amount:
                warn(
                    f"납품서 금액({document.total_amount:,}원)이 "
                    f"견적서({source.total_amount:,}원)와 다릅니다."
                )
            quoted = {(i.name, i.spec or ""): i.quantity for i in source.items}
            for item in document.items:
                quantity = quoted.get((item.name, item.spec or ""))
                if quantity is None:
                    warn(f"{item.name}: 견적서에 없는 품목입니다.")
                elif quantity != item.quantity:
                    warn(f"{item.name}: 수량 {item.quantity:,}개 (견적서 {quantity:,}개)")
    return result(issues)