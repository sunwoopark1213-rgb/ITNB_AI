import hashlib
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4
from typing import Literal

from fastapi import (
    APIRouter, Depends, File, Form, HTTPException, Query, Request, Response,
    UploadFile,
)
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import files
from app.auth import audit, get_current_user, get_db, require_roles
from app.models import Template, TemplateGroup, TemplateVersion, User
from app.template_analysis import (
    MAX_SIZE, InvalidFile, analyze, detect_kind, summarize_changes,
)
from app.work import find, save

router = APIRouter(prefix="/api", tags=["templates"])
manager = require_roles("admin", "executive")
XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
MEDIA = {
    "xlsx": XLSX, "docx": DOCX, "xls": "application/vnd.ms-excel",
    "pdf": "application/pdf", "csv": "text/csv", "txt": "text/plain",
}


class GroupIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(min_length=1, max_length=100)
    description: str | None = Field(default=None, max_length=500)


class GroupOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    description: str | None


class VersionBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    version_no: int
    filename: str
    size: int
    note: str | None
    is_current: bool
    created_at: datetime


class VersionDetail(VersionBrief):
    analysis: dict
    fields: list | None
    change_summary: list | None


class TemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    group_id: int
    group_name: str
    doc_type: str
    description: str | None
    is_active: bool
    updated_at: datetime
    current_version: VersionBrief | None


class TemplateDetail(TemplateOut):
    versions: list[VersionDetail]


class TemplatePatch(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=200)
    group_id: int | None = None
    doc_type: str | None = Field(default=None, min_length=1, max_length=50)
    description: str | None = Field(default=None, max_length=1000)
    is_active: bool | None = None


class FieldItem(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    label: str = Field(min_length=1, max_length=100)
    required: bool = False
    target: str | None = Field(default=None, max_length=150)
    type: Literal["text", "number"] = "text"
    role: Literal["supply", "vat", "total"] | None = None


class FieldsIn(BaseModel):
    fields: list[FieldItem] = Field(max_length=200)


def read_upload(file: UploadFile):
    name = Path((file.filename or "").replace("\\", "/")).name
    if not name or len(name) > 200:
        raise HTTPException(status_code=422, detail="파일 이름을 확인하세요.")
    data = file.file.read(MAX_SIZE + 1)
    if len(data) > MAX_SIZE:
        raise HTTPException(status_code=413, detail="10MB를 넘습니다.")
    try:
        kind = detect_kind(name, data)
    except InvalidFile as error:
        raise HTTPException(status_code=422, detail=str(error))
    return name, data, kind


def active_group(db: Session, group_id: int) -> TemplateGroup:
    group = db.get(TemplateGroup, group_id)
    if group is None or not group.is_active:
        raise HTTPException(status_code=422, detail="그룹을 확인하세요.")
    return group


def add_version(db, template, name, data, kind, note, user) -> Path:
    from app.validator import root
    directory = root() / "templates"
    directory.mkdir(parents=True, exist_ok=True)
    stored_name = uuid4().hex
    path = directory / stored_name
    path.write_bytes(data)

    analysis = analyze(kind, data)
    previous = template.current_version
    changes = summarize_changes(previous.analysis, analysis) if previous else None
    if previous:
        previous.is_current = False
        db.flush()  # 최신 버전은 항상 하나만 유지
    number = max((v.version_no for v in template.versions), default=0) + 1
    template.versions.append(
        TemplateVersion(
            version_no=number, filename=name, stored_name=stored_name,
            kind=kind, size=len(data), sha256=hashlib.sha256(data).hexdigest(),
            analysis=analysis, change_summary=changes, note=note or None,
            is_current=True, uploaded_by=user.id,
        )
    )
    template.updated_at = datetime.now(timezone.utc)
    return path


@router.get("/template-groups", response_model=list[GroupOut])
def list_groups(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    query = select(TemplateGroup).where(TemplateGroup.is_active)
    return db.scalars(query.order_by(TemplateGroup.name)).all()


@router.post("/template-groups", response_model=GroupOut, status_code=201)
def create_group(
    data: GroupIn, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    group = db.scalar(select(TemplateGroup).where(TemplateGroup.name == data.name))
    if group and group.is_active:
        raise HTTPException(status_code=409, detail="이미 있는 그룹입니다.")
    if group:  # 삭제했던 그룹은 다시 사용
        group.is_active = True
        group.description = data.description
    else:
        group = TemplateGroup(**data.model_dump())
        db.add(group)
    return save(db, group, GroupOut, "template_group", "create", request, user)


@router.put("/template-groups/{group_id}", response_model=GroupOut)
def update_group(
    group_id: int, data: GroupIn, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    group = find(db, TemplateGroup, group_id)
    other = db.scalar(select(TemplateGroup).where(TemplateGroup.name == data.name))
    if other and other.id != group.id:
        raise HTTPException(status_code=409, detail="이미 있는 그룹입니다.")
    group.name, group.description = data.name, data.description
    return save(db, group, GroupOut, "template_group", "update", request, user)


@router.delete("/template-groups/{group_id}", status_code=204)
def delete_group(
    group_id: int, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    group = find(db, TemplateGroup, group_id)
    remaining = db.scalars(
        select(Template.id).where(Template.group_id == group.id, Template.is_active)
    ).all()
    if remaining:
        raise HTTPException(
            status_code=409,
            detail=f"양식 {len(remaining)}개가 있습니다. 다른 그룹으로 옮긴 뒤 삭제하세요.",
        )
    group.is_active = False
    save(db, group, GroupOut, "template_group", "delete", request, user)
    return Response(status_code=204)


@router.get("/templates", response_model=list[TemplateOut])
def list_templates(
    q: str = Query(default="", max_length=100),
    group_id: int | None = None,
    doc_type: str | None = Query(default=None, max_length=50),
    is_active: bool | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Template)
    if q:
        query = query.where(Template.name.icontains(q, autoescape=True))
    if group_id is not None:
        query = query.where(Template.group_id == group_id)
    if doc_type:
        query = query.where(Template.doc_type == doc_type)
    if is_active is not None:
        query = query.where(Template.is_active == is_active)
    query = query.order_by(Template.name, Template.id).limit(limit).offset(offset)
    return db.scalars(query).all()


@router.post("/templates", response_model=TemplateDetail, status_code=201)
def create_template(
    request: Request,
    file: UploadFile = File(...),
    name: str = Form(..., min_length=1, max_length=200),
    group_id: int = Form(...),
    doc_type: str = Form(..., min_length=1, max_length=50),
    description: str | None = Form(None, max_length=1000),
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    filename, data, kind = read_upload(file)
    group = active_group(db, group_id)
    template = Template(
        name=name.strip(), group_id=group.id, doc_type=doc_type.strip(),
        description=description or None, created_by=user.id,
    )
    db.add(template)
    path = add_version(db, template, filename, data, kind, None, user)
    try:
        return save(db, template, TemplateDetail, "template", "create", request, user)
    except Exception:
        path.unlink(missing_ok=True)
        raise


@router.get("/templates/{template_id}", response_model=TemplateDetail)
def get_template(
    template_id: int, user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    template = db.get(Template, template_id)
    if template is None:
        raise HTTPException(status_code=404, detail="양식을 찾을 수 없습니다.")
    return template


@router.patch("/templates/{template_id}", response_model=TemplateDetail)
def update_template(
    template_id: int, data: TemplatePatch, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    template = db.get(Template, template_id, with_for_update=True)
    if template is None:
        raise HTTPException(status_code=404, detail="양식을 찾을 수 없습니다.")
    changes = data.model_dump(exclude_unset=True)
    for key in ("name", "group_id", "doc_type", "is_active"):
        if key in changes and changes[key] is None:
            raise HTTPException(status_code=422, detail="값을 확인하세요.")
    if "group_id" in changes and changes["group_id"] != template.group_id:
        active_group(db, changes["group_id"])
    for key, value in changes.items():
        setattr(template, key, value)
    template.updated_at = datetime.now(timezone.utc)
    return save(db, template, TemplateDetail, "template", "update", request, user)


@router.post(
    "/templates/{template_id}/versions", response_model=TemplateDetail, status_code=201
)
def upload_version(
    template_id: int, request: Request,
    file: UploadFile = File(...),
    note: str | None = Form(None, max_length=500),
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    filename, data, kind = read_upload(file)
    template = db.get(Template, template_id, with_for_update=True)
    if template is None:
        raise HTTPException(status_code=404, detail="양식을 찾을 수 없습니다.")
    path = add_version(db, template, filename, data, kind, note, user)
    try:
        return save(db, template, TemplateDetail, "template", "version", request, user)
    except Exception:
        path.unlink(missing_ok=True)
        raise


def find_version(db: Session, version_id: int, lock=False) -> TemplateVersion:
    version = db.get(TemplateVersion, version_id, with_for_update=lock)
    if version is None:
        raise HTTPException(status_code=404, detail="버전을 찾을 수 없습니다.")
    return version


@router.post("/templates/versions/{version_id}/restore", response_model=TemplateDetail)
def restore_version(
    version_id: int, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    version = find_version(db, version_id)
    template = db.get(Template, version.template_id, with_for_update=True)
    for other in template.versions:
        if other.is_current and other.id != version.id:
            other.is_current = False
    db.flush()
    version.is_current = True
    template.updated_at = datetime.now(timezone.utc)
    return save(db, template, TemplateDetail, "template", "restore", request, user)


@router.put("/templates/versions/{version_id}/fields", response_model=VersionDetail)
def confirm_fields(
    version_id: int, data: FieldsIn, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    version = find_version(db, version_id)
    version.fields = [item.model_dump() for item in data.fields]
    return save(db, version, VersionDetail, "template_version", "fields", request, user)


@router.get("/templates/versions/{version_id}/download")
def download_version(
    version_id: int, request: Request,
    user: User = Depends(get_current_user), db: Session = Depends(get_db),
):
    version = find_version(db, version_id)
    path = files.FILES_DIR / "templates" / version.stored_name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="파일이 없습니다.")
    audit(
        db, "template_download", request, user_id=user.id, email=user.email,
        target_type="template_version", target_id=version.id,
    )
    db.commit()
    return FileResponse(
        path, media_type=MEDIA[version.kind], filename=version.filename,
        headers={"X-Content-Type-Options": "nosniff"},
    )


@router.post("/templates/versions/{version_id}/reanalyze", response_model=VersionDetail)
def reanalyze_version(
    version_id: int, request: Request,
    user: User = Depends(manager), db: Session = Depends(get_db),
):
    version = find_version(db, version_id)
    path = files.FILES_DIR / "templates" / version.stored_name
    if not path.is_file():
        raise HTTPException(status_code=404, detail="파일이 없습니다.")
    version.analysis = analyze(version.kind, path.read_bytes())
    return save(db, version, VersionDetail, "template_version", "reanalyze", request, user)