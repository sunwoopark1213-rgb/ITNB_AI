import os
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Cookie, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db import engine
from app.models import AuditLog, User, UserSession
from app.security import DUMMY_HASH, hash_token, new_token, verify_password

COOKIE_NAME = "itnb_session"
COOKIE_SECURE = os.getenv("COOKIE_SECURE", "false").lower() == "true"
SESSION_HOURS = 8
MAX_FAILURES = 5
LOCK_MINUTES = 15

router = APIRouter(prefix="/api/auth", tags=["auth"])


def get_db():
    with Session(engine) as db:
        yield db


class LoginRequest(BaseModel):
    email: str = Field(max_length=255)
    password: str = Field(min_length=1, max_length=128)


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    name: str
    position: str | None = None
    role: str


def audit(
    db, action, request, user_id=None, email=None, target_type=None, target_id=None
):
    ip = request.client.host if request.client else None
    db.add(
        AuditLog(
            action=action,
            user_id=user_id,
            email=email,
            ip=ip,
            target_type=target_type,
            target_id=target_id,
        )
    )


def get_current_user(
    token: str | None = Cookie(default=None, alias=COOKIE_NAME),
    db: Session = Depends(get_db),
) -> User:
    user = None
    if token:
        user = db.scalar(
            select(User)
            .join(UserSession, UserSession.user_id == User.id)
            .where(
                UserSession.token_hash == hash_token(token),
                UserSession.expires_at > datetime.now(timezone.utc),
                User.is_active,
            )
        )
    if user is None:
        raise HTTPException(status_code=401, detail="로그인이 필요합니다.")
    return user


def require_roles(*roles: str):
    def checker(user: User = Depends(get_current_user)) -> User:
        if user.role not in roles:
            raise HTTPException(status_code=403, detail="권한이 없습니다.")
        return user

    return checker


@router.post("/login", response_model=UserOut)
def login(
    data: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    email = data.email.strip().lower()
    now = datetime.now(timezone.utc)

    failures = db.scalar(
        select(func.count())
        .select_from(AuditLog)
        .where(
            AuditLog.email == email,
            AuditLog.action == "login_failed",
            AuditLog.created_at > now - timedelta(minutes=LOCK_MINUTES),
        )
    )
    if failures >= MAX_FAILURES:
        raise HTTPException(status_code=429, detail="잠시 후 다시 시도하세요.")

    user = db.scalar(select(User).where(User.email == email))
    valid = verify_password(user.password_hash if user else DUMMY_HASH, data.password)
    if user is None or not valid or not user.is_active:
        audit(db, "login_failed", request, email=email)
        db.commit()
        raise HTTPException(status_code=401, detail="이메일 또는 비밀번호가 틀립니다.")

    result = UserOut.model_validate(user)
    token = new_token()
    db.add(
        UserSession(
            token_hash=hash_token(token),
            user_id=user.id,
            expires_at=now + timedelta(hours=SESSION_HOURS),
        )
    )
    audit(db, "login_success", request, user_id=user.id, email=email)
    db.commit()

    response.set_cookie(
        COOKIE_NAME,
        token,
        max_age=SESSION_HOURS * 3600,
        httponly=True,
        secure=COOKIE_SECURE,
        samesite="lax",
    )
    return result


@router.post("/logout")
def logout(
    request: Request,
    response: Response,
    token: str | None = Cookie(default=None, alias=COOKIE_NAME),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    audit(db, "logout", request, user_id=user.id, email=user.email)
    db.execute(delete(UserSession).where(UserSession.token_hash == hash_token(token)))
    db.commit()
    response.delete_cookie(COOKIE_NAME)
    return {"status": "ok"}


@router.get("/me", response_model=UserOut)
def me(user: User = Depends(get_current_user)):
    return user


@router.get("/admin-check")
def admin_check(user: User = Depends(require_roles("admin"))):
    return {"status": "ok"}