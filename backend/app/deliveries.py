from datetime import date, datetime
from typing import Literal

from fastapi import (
    APIRouter, BackgroundTasks, Depends, HTTPException, Query, Request,
)
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user, get_db, require_roles
from app.models import (
    KST, Attachment, Customer, Delivery, Document, Project, PurchaseOrder, User,
)
from app.notify import send_slack
from app.work import check_reference, save

router = APIRouter(prefix="/api/deliveries", tags=["deliveries"])
manager = require_roles("admin", "executive")
DeliveryStatus = Literal["scheduled", "preparing", "delivered", "cancelled"]
InspectionStatus = Literal[
    "not_required", "scheduled", "in_progress", "passed", "failed", "reinspect"
]
INSPECTION_FLOW = {
    "not_required": {"scheduled"},
    "scheduled": {"not_required", "in_progress", "passed", "failed"},
    "in_progress": {"passed", "failed"},
    "failed": {"reinspect"},
    "reinspect": {"in_progress", "passed", "failed"},
    "passed": set(),
}
NEEDS_DELIVERED = {"in_progress", "passed", "failed", "reinspect"}


def today() -> date:
    return datetime.now(KST).date()


class DeliveryIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    title: str = Field(min_length=1, max_length=200)
    customer_id: int | None = None
    project_id: int | None = None
    purchase_order_id: int | None = None
    document_id: int | None = None
    scheduled_date: date
    inspection_required: bool = True
    inspection_scheduled_date: date | None = None
    inspection_file_id: int | None = None
    memo: str | None = Field(default=None, max_length=2000)

    @field_validator("memo")
    @classmethod
    def empty_to_none(cls, value):
        return value or None


class DeliveryOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    customer_id: int | None
    customer_name: str | None
    project_id: int | None
    project_name: str | None
    purchase_order_id: int | None
    purchase_order_number: str | None
    document_id: int | None
    document_number: str | None
    scheduled_date: date
    delivered_date: date | None
    status: str
    inspection_status: str
    inspection_scheduled_date: date | None
    inspection_date: date | None
    inspection_note: str | None
    inspection_file_id: int | None
    inspection_file_name: str | None
    memo: str | None
    is_delayed: bool
    inspection_overdue: bool


class DeliverIn(BaseModel):
    delivered_date: date


class StatusIn(BaseModel):
    status: Literal["scheduled", "preparing"]


class InspectionIn(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    status: InspectionStatus
    inspection_date: date | None = None
    note: str | None = Field(default=None, max_length=1000)
    file_id: int | None = None


def find_active(db: Session, delivery_id: int, lock=False) -> Delivery:
    delivery = db.get(Delivery, delivery_id, with_for_update=lock)
    if delivery is None or not delivery.is_active:
        raise HTTPException(status_code=404, detail="납품 건을 찾을 수 없습니다.")
    return delivery


def check_file(db: Session, file_id, current_id=None):
    if file_id is None or file_id == current_id:
        return
    attachment = db.get(Attachment, file_id)
    if attachment is None or not attachment.is_active or attachment.category != "inspection":
        raise HTTPException(status_code=422, detail="검수확인서 파일을 확인하세요.")


def apply_links(db: Session, delivery: Delivery, data: DeliveryIn):
    check_reference(db, Customer, data.customer_id, delivery.customer_id)
    check_reference(db, Project, data.project_id, delivery.project_id)
    check_file(db, data.inspection_file_id, delivery.inspection_file_id)

    if data.purchase_order_id not in (None, delivery.purchase_order_id):
        order = db.get(PurchaseOrder, data.purchase_order_id)
        if order is None or order.status == "cancelled":
            raise HTTPException(status_code=422, detail="발주서를 확인하세요.")
    if data.document_id not in (None, delivery.document_id):
        document = db.get(Document, data.document_id)
        if document is None or not document.is_active or document.kind != "delivery":
            raise HTTPException(status_code=422, detail="납품서만 연결할 수 있습니다.")

    delivery.title = data.title
    delivery.customer_id = data.customer_id
    delivery.project_id = data.project_id
    delivery.purchase_order_id = data.purchase_order_id
    delivery.document_id = data.document_id
    delivery.scheduled_date = data.scheduled_date
    delivery.inspection_scheduled_date = data.inspection_scheduled_date
    delivery.inspection_file_id = data.inspection_file_id
    delivery.memo = data.memo
    if delivery.inspection_status in (None, "scheduled", "not_required"):
        delivery.inspection_status = (
            "scheduled" if data.inspection_required else "not_required"
        )


@router.get("", response_model=list[DeliveryOut])
def list_deliveries(
    status: DeliveryStatus | None = None,
    inspection_status: InspectionStatus | None = None,
    customer_id: int | None = None,
    project_id: int | None = None,
    delayed: bool | None = None,
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Delivery).where(Delivery.is_active)
    if status:
        query = query.where(Delivery.status == status)
    if inspection_status:
        query = query.where(Delivery.inspection_status == inspection_status)
    if customer_id is not None:
        query = query.where(Delivery.customer_id == customer_id)
    if project_id is not None:
        query = query.where(Delivery.project_id == project_id)
    if delayed:
        query = query.where(
            Delivery.status.in_(("scheduled", "preparing")),
            Delivery.scheduled_date < today(),
        )
    query = query.order_by(Delivery.scheduled_date, Delivery.id)
    return db.scalars(query.limit(limit).offset(offset)).all()


@router.get("/{delivery_id}", response_model=DeliveryOut)
def get_delivery(
    delivery_id: int,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return find_active(db, delivery_id)


@router.post("", response_model=DeliveryOut, status_code=201)
def create_delivery(
    data: DeliveryIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    delivery = Delivery(status="scheduled", created_by=user.id)
    apply_links(db, delivery, data)
    db.add(delivery)
    return save(db, delivery, DeliveryOut, "delivery", "create", request, user)


@router.put("/{delivery_id}", response_model=DeliveryOut)
def update_delivery(
    delivery_id: int,
    data: DeliveryIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    delivery = find_active(db, delivery_id, lock=True)
    if delivery.status == "cancelled":
        raise HTTPException(status_code=409, detail="취소된 납품 건은 수정할 수 없습니다.")
    apply_links(db, delivery, data)
    return save(db, delivery, DeliveryOut, "delivery", "update", request, user)


@router.post("/{delivery_id}/status", response_model=DeliveryOut)
def change_status(
    delivery_id: int,
    data: StatusIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    delivery = find_active(db, delivery_id, lock=True)
    if delivery.status not in ("scheduled", "preparing"):
        raise HTTPException(status_code=409, detail="이 상태에서는 바꿀 수 없습니다.")
    delivery.status = data.status
    return save(db, delivery, DeliveryOut, "delivery", "status", request, user)


@router.post("/{delivery_id}/deliver", response_model=DeliveryOut)
def deliver(
    delivery_id: int,
    data: DeliverIn,
    request: Request,
    background: BackgroundTasks,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    delivery = find_active(db, delivery_id, lock=True)
    if delivery.status not in ("scheduled", "preparing"):
        raise HTTPException(status_code=409, detail="납품 완료로 바꿀 수 없는 상태입니다.")
    if data.delivered_date > today():
        raise HTTPException(
            status_code=422, detail="미래 날짜는 납품 완료로 기록할 수 없습니다."
        )
    delivery.status = "delivered"
    delivery.delivered_date = data.delivered_date
    result = save(db, delivery, DeliveryOut, "delivery", "deliver", request, user)
    background.add_task(send_slack, f"[DEMO] 납품 #{delivery_id} 완료")
    return result


@router.post("/{delivery_id}/cancel", response_model=DeliveryOut)
def cancel(
    delivery_id: int,
    request: Request,
    user: User = Depends(manager),
    db: Session = Depends(get_db),
):
    delivery = find_active(db, delivery_id, lock=True)
    if delivery.status not in ("scheduled", "preparing"):
        raise HTTPException(status_code=409, detail="취소할 수 없는 상태입니다.")
    delivery.status = "cancelled"
    return save(db, delivery, DeliveryOut, "delivery", "cancel", request, user)


@router.post("/{delivery_id}/inspection", response_model=DeliveryOut)
def set_inspection(
    delivery_id: int,
    data: InspectionIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    delivery = find_active(db, delivery_id, lock=True)
    if data.status not in INSPECTION_FLOW[delivery.inspection_status]:
        raise HTTPException(status_code=409, detail="이 검수 상태로 바꿀 수 없습니다.")
    if data.status in NEEDS_DELIVERED and delivery.status != "delivered":
        raise HTTPException(status_code=409, detail="납품 완료 후에만 검수할 수 있습니다.")
    if data.status in ("passed", "failed") and data.inspection_date is None:
        raise HTTPException(status_code=422, detail="검수일을 입력하세요.")
    check_file(db, data.file_id, delivery.inspection_file_id)

    delivery.inspection_status = data.status
    if data.inspection_date is not None:
        delivery.inspection_date = data.inspection_date
    if data.note is not None:
        delivery.inspection_note = data.note or None
    if data.file_id is not None:
        delivery.inspection_file_id = data.file_id
    return save(db, delivery, DeliveryOut, "delivery", "inspection", request, user)