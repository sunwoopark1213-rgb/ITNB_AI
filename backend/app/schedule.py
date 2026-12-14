from fastapi import APIRouter, Depends, Query, Request, Response
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import get_current_user, get_db, require_roles
from app.models import Customer, Event, Project, User
from app.work import InputModel, check_reference, find, save

router = APIRouter(prefix="/api/events", tags=["events"])


class EventIn(InputModel):
    title: str = Field(min_length=1, max_length=200)
    location: str | None = Field(default=None, max_length=200)
    start_at: AwareDatetime
    end_at: AwareDatetime
    customer_id: int | None = None
    project_id: int | None = None

    @field_validator("location")
    @classmethod
    def blank_location(cls, value):
        return value or None

    @model_validator(mode="after")
    def check_times(self):
        if self.end_at < self.start_at:
            raise ValueError("종료가 시작보다 빠를 수 없습니다.")
        return self


class EventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    location: str | None
    start_at: AwareDatetime
    end_at: AwareDatetime
    customer_id: int | None
    customer_name: str | None
    project_id: int | None
    project_name: str | None
    description: str | None


@router.get("", response_model=list[EventOut])
def list_events(
    start: AwareDatetime | None = None,
    end: AwareDatetime | None = None,
    limit: int = Query(default=50, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    query = select(Event).where(Event.is_active)
    if start:
        query = query.where(Event.end_at >= start)
    if end:
        query = query.where(Event.start_at < end)
    query = query.order_by(Event.start_at, Event.id).limit(limit).offset(offset)
    return db.scalars(query).all()


@router.post("", response_model=EventOut, status_code=201)
def create_event(
    data: EventIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    check_reference(db, Customer, data.customer_id)
    check_reference(db, Project, data.project_id)
    event = Event(**data.model_dump(), created_by=user.id)
    db.add(event)
    return save(db, event, EventOut, "event", "create", request, user)


@router.put("/{event_id}", response_model=EventOut)
def update_event(
    event_id: int,
    data: EventIn,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    event = find(db, Event, event_id)
    check_reference(db, Customer, data.customer_id, event.customer_id)
    check_reference(db, Project, data.project_id, event.project_id)
    for key, value in data.model_dump().items():
        setattr(event, key, value)
    return save(db, event, EventOut, "event", "update", request, user)


@router.delete("/{event_id}", status_code=204)
def delete_event(
    event_id: int,
    request: Request,
    user: User = Depends(require_roles("admin", "executive")),
    db: Session = Depends(get_db),
):
    event = find(db, Event, event_id)
    event.is_active = False
    save(db, event, EventOut, "event", "delete", request, user)
    return Response(status_code=204)