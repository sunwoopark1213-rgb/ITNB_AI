from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user, get_db, require_roles
from app.models import Attachment, Document, Product, User
from app.work import find, save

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
    level: Literal["error", "warning"]
    message: str


class CheckResult(BaseModel):
    ok: bool
    issues: list[Issue]


def result(issues):
    return CheckResult(ok=not issues, issues=issues)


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