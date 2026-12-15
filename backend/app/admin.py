from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import audit, get_db, require_roles
from app.models import AuditLog, User, UserSession
from app.security import hash_password

router = APIRouter(prefix="/api/admin", tags=["admin"])
admin_only = require_roles("admin")
Role = Literal["admin", "executive", "staff"]


class UserAdmin(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    role: str
    is_active: bool


class UserCreate(BaseModel):
    email: str = Field(max_length=255, pattern=r"^\s*[^@\s]+@[^@\s]+\s*$")
    name: str = Field(min_length=1, max_length=100)
    role: Role
    password: str = Field(min_length=12, max_length=128)


class UserPatch(BaseModel):
    role: Role | None = None
    is_active: bool | None = None
    password: str | None = Field(default=None, min_length=12, max_length=128)


class LogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    action: str
    email: str | None
    ip: str | None
    target_type: str | None
    target_id: int | None
    created_at: datetime


def record(db, action, request, admin, target_id):
    audit(db, action, request, user_id=admin.id, email=admin.email,
          target_type="user", target_id=target_id)


@router.get("/users", response_model=list[UserAdmin])
def list_users(admin: User = Depends(admin_only), db: Session = Depends(get_db)):
    return db.scalars(select(User).order_by(User.id)).all()


@router.post("/users", response_model=UserAdmin, status_code=201)
def create_user(
    data: UserCreate,
    request: Request,
    admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    email = data.email.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=409, detail="이미 있는 이메일입니다.")
    user = User(
        email=email,
        name=data.name.strip(),
        role=data.role,
        password_hash=hash_password(data.password),
    )
    db.add(user)
    db.flush()
    db.refresh(user)
    record(db, "user_create", request, admin, user.id)
    result = UserAdmin.model_validate(user)
    db.commit()
    return result


@router.patch("/users/{user_id}", response_model=UserAdmin)
def update_user(
    user_id: int,
    data: UserPatch,
    request: Request,
    admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="계정이 없습니다.")
    if user.id == admin.id:
        # 관리자가 스스로 잠기는 일을 방지
        raise HTTPException(status_code=409, detail="본인 계정은 바꿀 수 없습니다.")

    if data.role is not None:
        user.role = data.role
    if data.is_active is not None:
        user.is_active = data.is_active
    if data.password is not None:
        user.password_hash = hash_password(data.password)
    # 변경된 계정은 다시 로그인해야 함
    db.execute(delete(UserSession).where(UserSession.user_id == user.id))
    record(db, "user_update", request, admin, user.id)
    result = UserAdmin.model_validate(user)
    db.commit()
    return result


@router.get("/audit", response_model=list[LogOut])
def audit_logs(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    admin: User = Depends(admin_only),
    db: Session = Depends(get_db),
):
    query = select(AuditLog).order_by(AuditLog.id.desc())
    return db.scalars(query.limit(limit).offset(offset)).all()