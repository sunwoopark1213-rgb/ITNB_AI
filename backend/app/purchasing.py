from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user, get_db, require_roles
from app.models import Category, Supplier, User
from app.work import find, save

router = APIRouter(prefix="/api", tags=["purchasing"])
manager = require_roles("admin", "executive")


class SupplierIn(BaseModel):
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


class SupplierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    business_number: str | None
    contact_name: str | None
    phone: str | None
    email: str | None
    memo: str | None


class CategoryIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    group_name: str = Field(min_length=1, max_length=50)
    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


class CategoryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    group_name: str
    name: str
    description: str | None


def check_business_number(db, number, current_id=None):
    if number is None:
        return
    other = db.scalar(select(Supplier.id).where(Supplier.business_number == number))
    if other and other != current_id:
        raise HTTPException(
            status_code=409,
            detail="이미 등록된 사업자등록번호입니다(삭제된 공급사 포함).",
        )


def same_category(db, data: CategoryIn):
    return db.scalar(
        select(Category).where(
            Category.group_name == data.group_name, Category.name == data.name
        )
    )


@router.get("/suppliers", response_model=list[SupplierOut])
def list_suppliers(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Supplier).where(Supplier.is_active)
    query = query.order_by(Supplier.name, Supplier.id)
    return db.scalars(query.limit(limit).offset(offset)).all()


@router.post("/suppliers", response_model=SupplierOut, status_code=201)
def create_supplier(
    data: SupplierIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    check_business_number(db, data.business_number)
    supplier = Supplier(**data.model_dump())
    db.add(supplier)
    return save(db, supplier, SupplierOut, "supplier", "create", request, user)


@router.put("/suppliers/{supplier_id}", response_model=SupplierOut)
def update_supplier(
    supplier_id: int,
    data: SupplierIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    supplier = find(db, Supplier, supplier_id)
    check_business_number(db, data.business_number, supplier.id)
    for key, value in data.model_dump().items():
        setattr(supplier, key, value)
    return save(db, supplier, SupplierOut, "supplier", "update", request, user)


@router.delete("/suppliers/{supplier_id}", status_code=204)
def delete_supplier(
    supplier_id: int,
    request: Request,
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    supplier = find(db, Supplier, supplier_id)
    supplier.is_active = False
    save(db, supplier, SupplierOut, "supplier", "delete", request, user)
    return Response(status_code=204)


@router.get("/categories", response_model=list[CategoryOut])
def list_categories(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Category).where(Category.is_active)
    query = query.order_by(Category.group_name, Category.name)
    return db.scalars(query.limit(limit).offset(offset)).all()


@router.post("/categories", response_model=CategoryOut, status_code=201)
def create_category(
    data: CategoryIn,
    request: Request,
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    category = same_category(db, data)
    if category and category.is_active:
        raise HTTPException(status_code=409, detail="이미 있는 분류입니다.")
    if category:  # 삭제했던 분류는 다시 사용
        category.is_active = True
        category.description = data.description
    else:
        category = Category(**data.model_dump())
        db.add(category)
    return save(db, category, CategoryOut, "category", "create", request, user)


@router.put("/categories/{category_id}", response_model=CategoryOut)
def update_category(
    category_id: int,
    data: CategoryIn,
    request: Request,
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    category = find(db, Category, category_id)
    other = same_category(db, data)
    if other and other.id != category.id:
        raise HTTPException(status_code=409, detail="이미 있는 분류입니다.")
    for key, value in data.model_dump().items():
        setattr(category, key, value)
    return save(db, category, CategoryOut, "category", "update", request, user)


@router.delete("/categories/{category_id}", status_code=204)
def delete_category(
    category_id: int,
    request: Request,
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    category = find(db, Category, category_id)
    category.is_active = False
    save(db, category, CategoryOut, "category", "delete", request, user)
    return Response(status_code=204)