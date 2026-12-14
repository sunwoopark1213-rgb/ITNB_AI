from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import ai
from app.auth import audit, get_current_user, get_db
from app.emails import Category, find_own
from app.models import User

router = APIRouter(prefix="/api/emails", tags=["mail-ai"])


class Analysis(BaseModel):
    summary: str
    category: Category
    is_important: bool
    needs_reply: bool
    suspicious: bool


class Draft(BaseModel):
    draft: str


def provider():
    try:
        return ai.get_provider()
    except RuntimeError as error:
        raise HTTPException(status_code=501, detail=str(error))


def record(db, action, request, user, email_id):
    audit(db, action, request, user_id=user.id, email=user.email,
          target_type="email", target_id=email_id)
    db.commit()


@router.post("/{email_id}/analyze", response_model=Analysis)
def analyze(
    email_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = find_own(db, email_id, user)
    result = provider().analyze(ai.mask(item.subject), ai.mask(item.body))
    record(db, "ai_analyze", request, user, item.id)
    return result


@router.post("/{email_id}/draft", response_model=Draft)
def draft(
    email_id: int,
    request: Request,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    item = find_own(db, email_id, user)
    text = provider().draft_reply(
        ai.mask(item.sender_name), ai.mask(item.subject), ai.mask(item.body)
    )
    record(db, "ai_draft", request, user, item.id)
    return {"draft": text}