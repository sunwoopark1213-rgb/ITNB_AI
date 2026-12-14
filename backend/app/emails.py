import os
import poplib
from datetime import datetime
from typing import Literal
from urllib.parse import quote
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app import files, mail_sources
from app.auth import audit, get_current_user, get_db
from app.models import Customer, Email, User

router = APIRouter(prefix="/api/emails", tags=["emails"])
Category = Literal["quote", "billing", "general", "other"]


class EmailOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    sender_name: str
    sender_address: str
    subject: str
    received_at: datetime | None
    attachment_names: list[str]
    customer_name: str | None
    category: str
    is_important: bool
    needs_reply: bool


class EmailDetail(EmailOut):
    body: str
    draft: str | None


class EmailUpdate(BaseModel):
    category: Category | None = None
    is_important: bool | None = None
    needs_reply: bool | None = None
    draft: str | None = Field(default=None, max_length=10000)


class SyncResult(BaseModel):
    new: int
    failed: int


def source_name() -> str:
    return os.getenv("MAIL_PROVIDER", "demo").lower()


def find_own(db: Session, email_id: int, user: User) -> Email:
    item = db.get(Email, email_id)
    if item is None or item.owner_id != user.id or item.source != source_name():
        raise HTTPException(status_code=404, detail="메일을 찾을 수 없습니다.")
    return item


@router.post("/sync", response_model=SyncResult)
def sync(
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    source = source_name()
    if source not in ("demo", "pop3"):
        raise HTTPException(status_code=500, detail="메일 설정을 확인하세요.")
    # 실제 메일함은 지정한 계정 주인만 가져올 수 있음
    if source == "pop3" and user.email != os.getenv("MAIL_OWNER_EMAIL", "").lower():
        raise HTTPException(status_code=403, detail="이 메일함의 권한이 없습니다.")

    known = set(
        db.scalars(
            select(Email.uid).where(Email.owner_id == user.id, Email.source == source)
        )
    )
    fetch = mail_sources.fetch_pop3 if source == "pop3" else mail_sources.fetch_demo
    try:
        messages = fetch(known)
    except (poplib.error_proto, OSError, KeyError):
        raise HTTPException(status_code=502, detail="메일 서버에 연결하지 못했습니다.")

    mail_dir = files.FILES_DIR / "mail"
    mail_dir.mkdir(parents=True, exist_ok=True)
    written = []
    new = failed = 0
    try:
        for uid, raw in messages:
            try:
                data = mail_sources.parse_message(raw)
            except Exception:
                failed += 1
                continue
            customer_id = None
            if data["sender_address"]:
                customer_id = db.scalar(
                    select(Customer.id)
                    .where(
                        Customer.is_active,
                        func.lower(Customer.email) == data["sender_address"],
                    )
                    .limit(1)
                )
            raw_name = uuid4().hex
            path = mail_dir / raw_name
            path.write_bytes(raw)
            written.append(path)
            db.add(
                Email(
                    owner_id=user.id,
                    source=source,
                    uid=uid[:100],
                    customer_id=customer_id,
                    category="other",
                    raw_name=raw_name,
                    **data,
                )
            )
            new += 1
        audit(db, "email_sync", request, user_id=user.id, email=user.email)
        db.commit()
    except Exception as error:
        db.rollback()
        for path in written:
            path.unlink(missing_ok=True)
        if isinstance(error, IntegrityError):
            raise HTTPException(status_code=409, detail="이미 가져오는 중입니다.")
        raise
    return SyncResult(new=new, failed=failed)


@router.get("", response_model=list[EmailOut])
def list_emails(
    category: Category | None = None,
    needs_reply: bool = False,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Email).where(
        Email.owner_id == user.id, Email.source == source_name()
    )
    if category:
        query = query.where(Email.category == category)
    if needs_reply:
        query = query.where(Email.needs_reply)
    query = query.order_by(Email.received_at.desc().nulls_last(), Email.id.desc())
    return db.scalars(query.limit(limit).offset(offset)).all()


@router.get("/{email_id}", response_model=EmailDetail)
def get_email(
    email_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return find_own(db, email_id, user)


@router.patch("/{email_id}", response_model=EmailDetail)
def update_email(
    email_id: int,
    data: EmailUpdate,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = find_own(db, email_id, user)
    for key, value in data.model_dump(exclude_none=True).items():
        setattr(item, key, value)
    result = EmailDetail.model_validate(item)
    db.commit()
    return result


@router.get("/{email_id}/attachments/{index}")
def download_attachment(
    email_id: int,
    index: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = find_own(db, email_id, user)
    path = files.FILES_DIR / "mail" / (item.raw_name or "")
    found = None
    if item.raw_name and path.is_file():
        found = mail_sources.get_attachment(path.read_bytes(), index)
    if found is None:
        raise HTTPException(status_code=404, detail="첨부파일이 없습니다.")
    name, content = found
    audit(db, "email_attachment", request, user_id=user.id, email=user.email,
          target_type="email", target_id=item.id)
    db.commit()
    return Response(
        content=content,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(name)}",
            "X-Content-Type-Options": "nosniff",
        },
    )