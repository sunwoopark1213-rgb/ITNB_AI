import os
from datetime import date
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import audit, get_current_user, get_db, require_roles
from app.models import Attachment, Customer, Document, User
from app.work import check_reference, find, save

router = APIRouter(prefix="/api/files", tags=["files"])

FILES_DIR = Path(os.getenv("FILES_DIR", "/data/files"))
MAX_SIZE = 10 * 1024 * 1024
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
TYPES = {  # 확장자: (파일 앞부분, MIME)
    ".pdf": (b"%PDF-", "application/pdf"),
    ".png": (b"\x89PNG\r\n\x1a\n", "image/png"),
    ".jpg": (b"\xff\xd8\xff", "image/jpeg"),
    ".jpeg": (b"\xff\xd8\xff", "image/jpeg"),
    ".xlsx": (b"PK\x03\x04", XLSX),
}
Category = Literal["tax_invoice", "quote", "delivery", "contract", "inspection", "other"]


class AttachmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    category: str
    filename: str
    size: int
    customer_name: str | None
    document_number: str | None
    issue_date: date | None
    supply_amount: int | None
    vat_amount: int | None
    memo: str | None


@router.get("", response_model=list[AttachmentOut])
def list_files(
    category: Category | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Attachment).where(Attachment.is_active)
    if category:
        query = query.where(Attachment.category == category)
    query = query.order_by(Attachment.id.desc()).limit(limit).offset(offset)
    return db.scalars(query).all()


@router.post("", response_model=AttachmentOut, status_code=201)
def upload_file(
    request: Request,
    file: UploadFile = File(...),
    category: Category = Form(...),
    customer_id: int | None = Form(None),
    document_id: int | None = Form(None),
    issue_date: date | None = Form(None),
    supply_amount: int | None = Form(None, ge=0, le=10**13),
    vat_amount: int | None = Form(None, ge=0, le=10**13),
    memo: str | None = Form(None, max_length=2000),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    name = Path((file.filename or "").replace("\\", "/")).name
    suffix = Path(name).suffix.lower()
    if suffix not in TYPES or len(name) > 200:
        raise HTTPException(status_code=422, detail="허용되지 않는 파일입니다.")

    content = file.file.read(MAX_SIZE + 1)
    if len(content) > MAX_SIZE:
        raise HTTPException(status_code=413, detail="10MB를 넘습니다.")
    signature, content_type = TYPES[suffix]
    if not content.startswith(signature):
        raise HTTPException(status_code=422, detail="파일 내용이 형식과 다릅니다.")

    if category == "tax_invoice" and None in (issue_date, supply_amount, vat_amount):
        raise HTTPException(
            status_code=422,
            detail="세금계산서는 발행일, 공급가액, 부가세가 필요합니다.",
        )
    check_reference(db, Customer, customer_id)
    check_reference(db, Document, document_id)

    FILES_DIR.mkdir(parents=True, exist_ok=True)
    stored_name = uuid4().hex
    path = FILES_DIR / stored_name
    path.write_bytes(content)
    try:
        attachment = Attachment(
            category=category,
            filename=name,
            stored_name=stored_name,
            content_type=content_type,
            size=len(content),
            customer_id=customer_id,
            document_id=document_id,
            issue_date=issue_date,
            supply_amount=supply_amount,
            vat_amount=vat_amount,
            memo=memo or None,
            created_by=user.id,
        )
        db.add(attachment)
        return save(
            db, attachment, AttachmentOut, "attachment", "create", request, user
        )
    except Exception:
        path.unlink(missing_ok=True)
        raise


@router.get("/{file_id}/download")
def download_file(
    file_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    attachment = find(db, Attachment, file_id)
    path = FILES_DIR / attachment.stored_name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="파일이 없습니다.")
    response = FileResponse(
        path,
        media_type=attachment.content_type,
        filename=attachment.filename,
        headers={"X-Content-Type-Options": "nosniff"},
    )
    audit(
        db,
        "attachment_download",
        request,
        user_id=user.id,
        email=user.email,
        target_type="attachment",
        target_id=attachment.id,
    )
    db.commit()
    return response


@router.delete("/{file_id}", status_code=204)
def delete_file(
    file_id: int,
    request: Request,
    user: User = Depends(require_roles("admin", "executive")),
    db: Session = Depends(get_db),
):
    # 증빙 보존을 위해 파일은 남기고 목록에서만 숨김
    attachment = find(db, Attachment, file_id)
    attachment.is_active = False
    save(db, attachment, AttachmentOut, "attachment", "delete", request, user)
    return Response(status_code=204)