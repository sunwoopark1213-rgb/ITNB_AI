import hashlib
import json
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.auth import audit, get_current_user, get_db
from app.models import Approval, ApprovalEvent, Document, User
from app.notify import send_slack

router = APIRouter(prefix="/api/approvals", tags=["approvals"])
Status = Literal["pending", "approved", "rejected", "cancelled"]
APPROVER_ROLES = ("admin", "executive")


class ApprovalIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    content: str = Field(min_length=1, max_length=5000)
    amount: int | None = Field(default=None, ge=0, le=10**13)
    approver_id: int
    document_id: int | None = None


class Decision(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    comment: str = Field(default="", max_length=1000)


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    actor_name: str | None
    action: str
    comment: str
    created_at: datetime


class ApprovalOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    content: str
    amount: int | None
    status: str
    requester_id: int | None
    requester_name: str | None
    approver_id: int | None
    approver_name: str | None
    document_number: str | None
    created_at: datetime
    events: list[EventOut]


class Approver(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str


def fingerprint(document: Document) -> str:
    data = [
        document.kind,
        document.customer_id,
        document.issue_date.isoformat(),
        document.tax_type,
        document.total_amount,
        [[i.name, i.spec, i.quantity, i.unit_price] for i in document.items],
    ]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()


def can_view(approval: Approval, user: User) -> bool:
    return user.role == "admin" or user.id in (
        approval.requester_id,
        approval.approver_id,
    )


def find_visible(db, approval_id, user, lock=False) -> Approval:
    approval = db.get(Approval, approval_id, with_for_update=lock)
    if approval is None or not can_view(approval, user):
        raise HTTPException(status_code=404, detail="결재를 찾을 수 없습니다.")
    return approval


def record(db, approval, action, comment, request, user) -> ApprovalOut:
    approval.events.append(
        ApprovalEvent(actor_id=user.id, action=action, comment=comment)
    )
    db.flush()
    db.refresh(approval)
    audit(
        db,
        f"approval_{action}",
        request,
        user_id=user.id,
        email=user.email,
        target_type="approval",
        target_id=approval.id,
    )
    result = ApprovalOut.model_validate(approval)
    db.commit()
    return result


@router.get("/approvers", response_model=list[Approver])
def approvers(
    user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    query = select(User).where(
        User.is_active, User.role.in_(APPROVER_ROLES), User.id != user.id
    )
    return db.scalars(query.order_by(User.name)).all()


@router.get("", response_model=list[ApprovalOut])
def list_approvals(
    status: Status | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Approval)
    if user.role != "admin":
        query = query.where(
            or_(Approval.requester_id == user.id, Approval.approver_id == user.id)
        )
    if status:
        query = query.where(Approval.status == status)
    query = query.order_by(Approval.id.desc()).limit(limit).offset(offset)
    return db.scalars(query).all()


@router.post("", response_model=ApprovalOut, status_code=201)
def create(
    data: ApprovalIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    approver = db.get(User, data.approver_id)
    if (
        approver is None
        or not approver.is_active
        or approver.role not in APPROVER_ROLES
        or approver.id == user.id
    ):
        raise HTTPException(status_code=422, detail="결재자를 확인하세요.")

    document_hash = None
    if data.document_id is not None:
        document = db.get(Document, data.document_id)
        if document is None or not document.is_active:
            raise HTTPException(status_code=422, detail="문서가 없습니다.")
        document_hash = fingerprint(document)

    approval = Approval(
        **data.model_dump(),
        requester_id=user.id,
        status="pending",
        document_hash=document_hash,
    )
    db.add(approval)
    db.flush()
    result = record(db, approval, "request", "", request, user)
    background.add_task(send_slack, f"[DEMO] 결재 #{result.id} 요청")
    return result


@router.get("/{approval_id}", response_model=ApprovalOut)
def get_approval(
    approval_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return find_visible(db, approval_id, user)


def decide(approval_id, status, data, request, background, user, db):
    approval = find_visible(db, approval_id, user, lock=True)
    allowed = (
        approval.requester_id if status == "cancelled" else approval.approver_id
    )
    if user.id != allowed or (
        status != "cancelled" and user.role not in APPROVER_ROLES
    ):
        raise HTTPException(status_code=403, detail="권한이 없습니다.")
    if approval.status != "pending":
        raise HTTPException(status_code=409, detail="이미 처리된 결재입니다.")
    if status == "rejected" and not data.comment:
        raise HTTPException(status_code=422, detail="반려 사유를 입력하세요.")
    if status == "approved" and approval.document_hash:
        document = approval.document
        if (
            document is None
            or not document.is_active
            or fingerprint(document) != approval.document_hash
        ):
            raise HTTPException(
                status_code=409,
                detail="요청 후 문서가 바뀌었습니다. 반려 후 다시 요청하세요.",
            )

    approval.status = status
    approval.decided_at = datetime.now(timezone.utc)
    action = {"approved": "approve", "rejected": "reject", "cancelled": "cancel"}
    result = record(db, approval, action[status], data.comment, request, user)
    label = {"approved": "승인", "rejected": "반려", "cancelled": "취소"}
    background.add_task(send_slack, f"[DEMO] 결재 #{result.id} {label[status]}")
    return result


@router.post("/{approval_id}/approve", response_model=ApprovalOut)
def approve(
    approval_id: int,
    data: Decision,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return decide(approval_id, "approved", data, request, background, user, db)


@router.post("/{approval_id}/reject", response_model=ApprovalOut)
def reject(
    approval_id: int,
    data: Decision,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return decide(approval_id, "rejected", data, request, background, user, db)


@router.post("/{approval_id}/cancel", response_model=ApprovalOut)
def cancel(
    approval_id: int,
    data: Decision,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return decide(approval_id, "cancelled", data, request, background, user, db)