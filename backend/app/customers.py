from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth import audit, get_current_user, get_db, require_roles
from app.models import Customer, User

router = APIRouter(prefix="/api/customers", tags=["customers"])


class CustomerIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=200)
    business_number: str | None = Field(default=None, max_length=20)
    contact_name: str | None = Field(default=None, max_length=100)
    phone: str | None = Field(default=None, max_length=50)
    email: str | None = Field(default=None, max_length=255)
    memo: str | None = Field(default=None, max_length=2000)

    @field_validator("business_number", "contact_name", "phone", "email", "memo")
    @classmethod
    def empty_to_none(cls, value):
        return value or None

    @field_validator("business_number")
    @classmethod
    def remove_hyphens(cls, value):
        return (value.replace("-", "") or None) if value else None


class CustomerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    business_number: str | None
    contact_name: str | None
    phone: str | None
    email: str | None
    memo: str | None
    updated_at: datetime


def find_customer(db: Session, customer_id: int) -> Customer:
    customer = db.get(Customer, customer_id)
    if customer is None or not customer.is_active:
        raise HTTPException(status_code=404, detail="고객사를 찾을 수 없습니다.")
    return customer


def save(db, customer, action, request, user) -> CustomerOut:
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=409,
            detail="이미 등록된 사업자등록번호입니다(삭제된 고객사 포함).",
        )
    db.refresh(customer)
    audit(
        db,
        action,
        request,
        user_id=user.id,
        email=user.email,
        target_type="customer",
        target_id=customer.id,
    )
    result = CustomerOut.model_validate(customer)
    db.commit()
    return result


@router.get("", response_model=list[CustomerOut])
def list_customers(
    q: str = Query(default="", max_length=100),
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Customer).where(Customer.is_active)
    if q:
        query = query.where(
            func.lower(Customer.name).contains(q.lower(), autoescape=True)
        )
    query = query.order_by(Customer.name, Customer.id).limit(limit).offset(offset)
    return db.scalars(query).all()


@router.get("/{customer_id}", response_model=CustomerOut)
def get_customer(
    customer_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return find_customer(db, customer_id)


@router.post("", response_model=CustomerOut, status_code=201)
def create_customer(
    data: CustomerIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    customer = Customer(**data.model_dump(), created_by=user.id)
    db.add(customer)
    return save(db, customer, "customer_create", request, user)


@router.put("/{customer_id}", response_model=CustomerOut)
def update_customer(
    customer_id: int,
    data: CustomerIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    customer = find_customer(db, customer_id)
    for key, value in data.model_dump().items():
        setattr(customer, key, value)
    return save(db, customer, "customer_update", request, user)


@router.delete("/{customer_id}", status_code=204)
def delete_customer(
    customer_id: int,
    request: Request,
    user: User = Depends(require_roles("admin", "executive")),
    db: Session = Depends(get_db),
):
    customer = find_customer(db, customer_id)
    customer.is_active = False
    save(db, customer, "customer_delete", request, user)
    return Response(status_code=204)