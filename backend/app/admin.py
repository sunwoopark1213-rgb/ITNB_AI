from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.auth import audit, get_current_user, get_db
from app.models import AuditLog, User, UserSession
from app.security import hash_password

router = APIRouter(prefix="/api/admin", tags=["admin"])
Position = Literal[
    "프로",
    "매니저",
    "주임",
    "대리",
    "과장",
    "차장",
    "부장",
    "이사",
    "상무",
    "전무",
    "부사장",
    "사장",
    "대표이사",
]


def account_manager(user: User = Depends(get_current_user)):
    if user.role == "admin" or (
        user.role == "executive" and user.position == "대표이사"
    ):
        return user
    raise HTTPException(403, "계정 관리 권한이 없습니다.")


def check_grant(actor, role, position, target=None):
    if actor.role != "admin" and (
        role == "admin"
        or position == "대표이사"
        or (target and (target.role == "admin" or target.position == "대표이사"))
    ):
        raise HTTPException(
            403, "관리자와 대표이사 계정은 관리자만 설정할 수 있습니다."
        )
    if position == "대표이사" and role != "executive":
        raise HTTPException(422, "대표이사 직급은 임원 권한과 함께 지정하세요.")


Role = Literal["admin", "executive", "staff"]


class UserAdmin(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    department: str | None = Field(default=None, max_length=50)
    position: Position | None = None
    role: str
    is_active: bool


class UserCreate(BaseModel):
    email: str = Field(max_length=255, pattern=r"^\s*[^@\s]+@[^@\s]+\s*$")
    name: str = Field(min_length=1, max_length=100)
    department: str | None = Field(default=None, max_length=50)
    position: Position | None = None
    role: Role
    password: str = Field(min_length=12, max_length=128)


class UserPatch(BaseModel):
    department: str | None = Field(default=None, max_length=50)
    position: Position | None = None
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
    audit(
        db,
        action,
        request,
        user_id=admin.id,
        email=admin.email,
        target_type="user",
        target_id=target_id,
    )


@router.get("/users", response_model=list[UserAdmin])
def list_users(admin: User = Depends(account_manager), db: Session = Depends(get_db)):
    return db.scalars(select(User).order_by(User.id)).all()


@router.post("/users", response_model=UserAdmin, status_code=201)
def create_user(
    data: UserCreate,
    request: Request,
    admin: User = Depends(account_manager),
    db: Session = Depends(get_db),
):
    check_grant(admin, data.role, data.position)
    if not data.name.strip() or not data.password.strip():
        raise HTTPException(422,"이름과 비밀번호는 공백만 입력할 수 없습니다.")
    email = data.email.strip().lower()
    if db.scalar(select(User.id).where(User.email == email)):
        raise HTTPException(status_code=409, detail="이미 있는 이메일입니다.")
    user = User(
        email=email,
        name=data.name.strip(),
        role=data.role,
        position=data.position,
        department=data.department,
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
    admin: User = Depends(account_manager),
    db: Session = Depends(get_db),
):
    if data.password is not None and not data.password.strip():
        raise HTTPException(422,"비밀번호를 공백만으로 설정할 수 없습니다.")
    if data.department and not data.department.strip():
        raise HTTPException(422,"부서명에는 공백만 입력할 수 없습니다.")
    user = db.get(User, user_id, with_for_update=True)
    if user is None:
        raise HTTPException(status_code=404, detail="계정이 없습니다.")
    if user.id == admin.id:
        # 관리자가 스스로 잠기는 일을 방지
        raise HTTPException(status_code=409, detail="본인 계정은 바꿀 수 없습니다.")

    position = data.position if "position" in data.model_fields_set else user.position
    check_grant(admin, data.role or user.role, position, user)
    user.position = position
    if data.department is not None:
        user.department = data.department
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
    admin: User = Depends(account_manager),
    db: Session = Depends(get_db),
):
    query = select(AuditLog).order_by(AuditLog.id.desc())
    return db.scalars(query.limit(limit).offset(offset)).all()
