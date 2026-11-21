"""Pilot feedback collection."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import admin, current_user, scoped
from app.models import PilotFeedback, User
from app.services import audit

router = APIRouter()


class FeedbackIn(BaseModel):
    category: str = Field(pattern="^(product|screening|scheduling|other)$")
    rating: int = Field(ge=1, le=5)
    message: str = Field(min_length=3, max_length=4000)


@router.post("/feedback")
def submit_feedback(
    body: FeedbackIn,
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    feedback = PilotFeedback(
        org_id=user.org_id,
        user_id=user.id,
        category=body.category,
        rating=body.rating,
        message=body.message.strip(),
    )
    db.add(feedback)
    db.flush()
    audit.record(
        db,
        org_id=user.org_id,
        user=user,
        action="feedback.submit",
        entity="pilot_feedback",
        entity_id=feedback.id,
        detail={"category": body.category, "rating": body.rating},
    )
    db.commit()
    return {"id": str(feedback.id), "ok": True}


@router.get("/feedback")
def list_feedback(
    user: User = Depends(admin),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        scoped(PilotFeedback, user).order_by(PilotFeedback.created_at.desc()).limit(100)
    ).all()
    return [
        {
            "id": str(row.id),
            "category": row.category,
            "rating": row.rating,
            "message": row.message,
            "created_at": row.created_at.isoformat(),
        }
        for row in rows
    ]
