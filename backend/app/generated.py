import hashlib
import re
from datetime import datetime
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import files, template_fill
from app.auth import audit, get_current_user, get_db
from app.emails import find_own
from app.models import Customer, GeneratedDocument, Project, PurchaseOrder, Template, User
from app.templates_api import MEDIA
from app.work import check_reference, save

router = APIRouter(prefix="/api/generated", tags=["generated"])


class ValuesIn(BaseModel):
    template_id: int
    values: dict[str, str] = Field(default_factory=dict)
    items: list[dict[str, str]] = Field(default_factory=list, max_length=100)
    tax_type: Literal["taxable", "zero"] = "taxable"

    @field_validator("values")
    @classmethod
    def check_values(cls, values):
        if len(values) > 200 or any(
            len(key) > 100 or len(value) > 2000 for key, value in values.items()
        ):
            raise ValueError("입력값이 너무 깁니다.")
        return values

    @field_validator("items")
    @classmethod
    def check_items(cls, items):
        for item in items:
            if len(item) > 30 or any(
                len(key) > 100 or len(value) > 2000 for key, value in item.items()
            ):
                raise ValueError("품목 입력값이 너무 깁니다.")
        return items


class SaveIn(ValuesIn):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    customer_id: int | None = None
    project_id: int | None = None
    source_type: Literal["order", "email"] | None = None
    source_id: int | None = None

    @model_validator(mode="after")
    def check_source(self):
        if (self.source_type is None) != (self.source_id is None):
            raise ValueError("근거 자료 정보가 올바르지 않습니다.")
        return self


class PreviewOut(BaseModel):
    template_name: str
    version_no: int
    kind: str
    rows: list[dict]
    item_rows: list[dict]
    issues: list[dict]
    can_save: bool


class GeneratedOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    template_name: str
    version_no: int
    kind: str
    filename: str
    size: int
    status: str
    issues: list[dict]
    rows: list[dict]
    item_rows: list[dict]
    source_type: str | None
    source_id: int | None
    source_label: str | None
    creator_name: str | None
    created_at: datetime


def load_context(db: Session, template_id: int):
    template = db.get(Template, template_id)
    version = template.current_version if template else None
    if template is None or not template.is_active or version is None:
        raise HTTPException(
            status_code=404,
            detail="사용 중인 양식이 없습니다. 양식 관리에서 먼저 등록하세요.",
        )
    if version.fields is None:
        raise HTTPException(status_code=409, detail="양식 항목을 먼저 확인하고 저장하세요.")
    path = files.FILES_DIR / "templates" / version.stored_name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="양식 파일이 없습니다.")
    return template, version, path.read_bytes()


def make_plan(version, data, values, items, tax_type):
    rows, issues, item_rows = template_fill.build_plan(
        version.kind, data, version.analysis, version.fields, values, items, tax_type
    )
    warnings = (
        template_fill.package_warnings(version.kind, data) if (rows or item_rows) else []
    )
    return rows, warnings + issues, item_rows


def has_error(issues):
    return any(item["level"] == "error" for item in issues)


@router.post("/preview", response_model=PreviewOut)
def preview(
    data: ValuesIn,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    template, version, content = load_context(db, data.template_id)
    rows, issues, item_rows = make_plan(
        version, content, data.values, data.items, data.tax_type
    )
    return PreviewOut(
        template_name=template.name,
        version_no=version.version_no,
        kind=version.kind,
        rows=rows,
        item_rows=item_rows,
        issues=issues,
        can_save=bool(rows or item_rows) and not has_error(issues),
    )


@router.post("", response_model=GeneratedOut, status_code=201)
def create(
    data: SaveIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    template, version, content = load_context(db, data.template_id)
    check_reference(db, Customer, data.customer_id)
    check_reference(db, Project, data.project_id)
    source_label = None
    if data.source_type == "order":
        order = db.get(PurchaseOrder, data.source_id)
        if order is None:
            raise HTTPException(status_code=422, detail="근거 발주서를 찾을 수 없습니다.")
        source_label = order.number
    elif data.source_type == "email":
        source_label = find_own(db, data.source_id, user).subject[:200]
    rows, issues, item_rows = make_plan(
        version, content, data.values, data.items, data.tax_type
    )
    errors = [item for item in issues if item["level"] == "error"]
    if errors or not (rows or item_rows):
        message = errors[0]["message"] if errors else "작성할 값이 없습니다."
        raise HTTPException(status_code=422, detail=message)

    output = template_fill.fill(version.kind, content, rows, item_rows, version.analysis)
    issues += template_fill.verify(version.kind, output, rows, item_rows)
    safe_title = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", data.title).strip()[:100]

    directory = files.FILES_DIR / "generated"
    directory.mkdir(parents=True, exist_ok=True)
    stored_name = uuid4().hex
    path = directory / stored_name
    path.write_bytes(output)
    try:
        document = GeneratedDocument(
            template_id=template.id,
            template_version_id=version.id,
            template_name=template.name,
            version_no=version.version_no,
            title=data.title,
            kind=version.kind,
            filename=f"{safe_title or 'document'}.{version.kind}",
            stored_name=stored_name,
            size=len(output),
            sha256=hashlib.sha256(output).hexdigest(),
            input_values=data.values,
            rows=rows,
            item_rows=item_rows,
            issues=issues,
            status="unverified" if has_error(issues) else "verified",
            customer_id=data.customer_id,
            project_id=data.project_id,
            source_type=data.source_type,
            source_id=data.source_id,
            source_label=source_label,
            created_by=user.id,
        )
        db.add(document)
        return save(db, document, GeneratedOut, "generated", "create", request, user)
    except Exception:
        path.unlink(missing_ok=True)
        raise


def find_visible(db: Session, document_id: int, user: User) -> GeneratedDocument:
    document = db.get(GeneratedDocument, document_id)
    manager = user.role in ("admin", "executive")
    if document is None or not (manager or document.created_by == user.id):
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    return document


@router.get("", response_model=list[GeneratedOut])
def list_documents(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(GeneratedDocument)
    if user.role not in ("admin", "executive"):
        query = query.where(GeneratedDocument.created_by == user.id)
    query = query.order_by(GeneratedDocument.id.desc()).limit(limit).offset(offset)
    return db.scalars(query).all()


@router.get("/{document_id}", response_model=GeneratedOut)
def get_document(
    document_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return find_visible(db, document_id, user)


@router.get("/{document_id}/download")
def download(
    document_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    document = find_visible(db, document_id, user)
    path = files.FILES_DIR / "generated" / document.stored_name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="파일이 없습니다.")
    audit(
        db, "generated_download", request, user_id=user.id, email=user.email,
        target_type="generated", target_id=document.id,
    )
    db.commit()
    return FileResponse(
        path,
        media_type=MEDIA[document.kind],
        filename=document.filename,
        headers={"X-Content-Type-Options": "nosniff"},
    )