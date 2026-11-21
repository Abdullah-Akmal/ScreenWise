"""Interview types, the interviews screen and the Google Calendar connection."""

import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.deps import current_user, owned, recruiter, scoped
from app.models import Application, BookingLink, Interview, InterviewType, Job, User, now_utc
from app.security import ALGO
from app.services import audit, scheduling
from app.services.calendar import GOOGLE_AUTH_URL, GOOGLE_SCOPES, GOOGLE_TOKEN_URL
from app.api.applications import candidate_out, is_hidden

router = APIRouter()


class WorkingHours(BaseModel):
    days: list[int] = Field(default=[0, 1, 2, 3, 4])
    start: str = Field(default="09:00", pattern=r"^\d{2}:\d{2}$")
    end: str = Field(default="17:00", pattern=r"^\d{2}:\d{2}$")


class InterviewTypeIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    duration_min: int = Field(default=30, ge=10, le=480)
    buffer_min: int = Field(default=15, ge=0, le=120)
    interviewer_ids: list[uuid.UUID] = Field(min_length=1, max_length=10)
    working_hours: WorkingHours = Field(default_factory=WorkingHours)
    job_id: uuid.UUID | None = None


def type_out(t: InterviewType, names: dict) -> dict:
    return {
        "id": str(t.id),
        "name": t.name,
        "duration_min": t.duration_min,
        "buffer_min": t.buffer_min,
        "interviewer_ids": [str(i) for i in t.interviewer_ids],
        "interviewers": [names.get(str(i), "Removed user") for i in t.interviewer_ids],
        "working_hours": t.working_hours,
        "job_id": str(t.job_id) if t.job_id else None,
    }


def _names(db: Session, user: User) -> dict[str, str]:
    return {str(u.id): u.name for u in db.scalars(scoped(User, user))}


def _validated(db: Session, body: InterviewTypeIn, user: User) -> dict:
    members = _names(db, user)
    if any(str(i) not in members for i in body.interviewer_ids):
        raise HTTPException(422, "Every interviewer must be a member of your team")
    if any(d < 0 or d > 6 for d in body.working_hours.days) or not body.working_hours.days:
        raise HTTPException(422, "Pick at least one working day")
    if body.working_hours.start >= body.working_hours.end:
        raise HTTPException(422, "Working hours must end after they start")
    if body.job_id:
        owned(db, Job, body.job_id, user)
    return {
        "name": body.name.strip(),
        "duration_min": body.duration_min,
        "buffer_min": body.buffer_min,
        "interviewer_ids": [str(i) for i in body.interviewer_ids],
        "working_hours": body.working_hours.model_dump(),
        "job_id": body.job_id,
    }


@router.get("/interview-types")
def list_types(user: User = Depends(current_user), db: Session = Depends(get_db)):
    names = _names(db, user)
    return [type_out(t, names) for t in db.scalars(scoped(InterviewType, user).order_by(InterviewType.created_at))]


@router.post("/interview-types")
def create_type(body: InterviewTypeIn, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    t = InterviewType(org_id=user.org_id, **_validated(db, body, user))
    db.add(t)
    db.flush()
    audit.record(db, org_id=user.org_id, user=user, action="interview_type.create", entity="interview_type", entity_id=t.id)
    db.commit()
    return type_out(t, _names(db, user))


@router.put("/interview-types/{type_id}")
def update_type(type_id: uuid.UUID, body: InterviewTypeIn, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    t = owned(db, InterviewType, type_id, user)
    for key, value in _validated(db, body, user).items():
        setattr(t, key, value)
    audit.record(db, org_id=user.org_id, user=user, action="interview_type.update", entity="interview_type", entity_id=t.id)
    db.commit()
    return type_out(t, _names(db, user))


@router.delete("/interview-types/{type_id}")
def delete_type(type_id: uuid.UUID, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    t = owned(db, InterviewType, type_id, user)
    if db.scalar(select(Interview).where(Interview.interview_type_id == t.id, Interview.status == "booked", Interview.end_at > now_utc())):
        raise HTTPException(409, "This interview type has upcoming interviews. Cancel them first.")
    audit.record(db, org_id=user.org_id, user=user, action="interview_type.delete", entity="interview_type", entity_id=t.id)
    db.delete(t)
    db.commit()
    return {"ok": True}


@router.get("/interviews")
def list_interviews(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Upcoming and recent interviews, plus invited candidates who have not booked yet."""
    org = user.org
    since = now_utc() - timedelta(days=14)
    interviews = db.scalars(
        scoped(Interview, user).where(Interview.start_at >= since).order_by(Interview.start_at)
    ).all()
    names = _names(db, user)

    def iv_out(iv: Interview) -> dict:
        app = iv.application
        t = iv.interview_type
        return {
            "id": str(iv.id),
            "application_id": str(app.id),
            "candidate": candidate_out(app.candidate, app, is_hidden(org, app))["label"],
            "job_title": app.job.title,
            "type": t.name,
            "interviewers": [names.get(str(i), "Removed user") for i in t.interviewer_ids],
            "start_at": iv.start_at.isoformat(),
            "end_at": iv.end_at.isoformat(),
            "status": iv.status,
            "meet_link": iv.meet_link,
        }

    pending_links = db.scalars(
        scoped(BookingLink, user).where(BookingLink.interview_id.is_(None)).order_by(BookingLink.created_at.desc()).limit(200)
    ).all()
    now = now_utc()
    pending = []
    seen: set[uuid.UUID] = set()
    for link in pending_links:
        if link.application_id in seen:
            continue
        seen.add(link.application_id)
        app = link.application
        if app.stage == "rejected":
            continue
        pending.append(
            {
                "application_id": str(app.id),
                "candidate": candidate_out(app.candidate, app, is_hidden(org, app))["label"],
                "job_title": app.job.title,
                "type": link.interview_type.name,
                "invited_at": link.created_at.isoformat(),
                "expires_at": link.expires_at.isoformat(),
                "status": "expired" if link.expires_at < now else "reminded" if link.nudged_at else "waiting",
            }
        )
    return {"interviews": [iv_out(i) for i in interviews], "pending": pending, "timezone": org.timezone}


@router.post("/interviews/{interview_id}/cancel")
def cancel_interview(interview_id: uuid.UUID, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    iv = owned(db, Interview, interview_id, user)
    if iv.status != "booked":
        raise HTTPException(409, "This interview is not booked")
    scheduling.cancel(db, iv, by="recruiter", user=user)
    return {"ok": True}


# ------------------------------------------------------- Google Calendar


def _redirect_uri() -> str:
    return f"{settings.api_url}/integrations/google/callback"


@router.get("/integrations/google/start")
def google_start(user: User = Depends(current_user)):
    """Where to send the user to connect their Google Calendar."""
    if not settings.use_google_calendar:
        raise HTTPException(
            409,
            "Google Calendar is not configured. Add GOOGLE_CLIENT_ID and GOOGLE_CLIENT_SECRET to .env. "
            "Until then ScreenWise uses a built-in test calendar.",
        )
    state = jwt.encode({"sub": str(user.id), "exp": datetime.now(timezone.utc) + timedelta(minutes=10)}, settings.jwt_secret, algorithm=ALGO)
    params = {
        "client_id": settings.google_client_id,
        "redirect_uri": _redirect_uri(),
        "response_type": "code",
        "scope": GOOGLE_SCOPES,
        "access_type": "offline",
        "prompt": "consent",
        "state": state,
    }
    return {"url": f"{GOOGLE_AUTH_URL}?{urlencode(params)}"}


@router.get("/integrations/google/callback")
def google_callback(code: str | None = None, state: str | None = None, error: str | None = None, db: Session = Depends(get_db)):
    """Google OAuth redirect: exchange the code and store the user's calendar tokens."""
    back = f"{settings.frontend_url}/settings"
    if error or not code or not state:
        return RedirectResponse(f"{back}?calendar=denied")
    try:
        payload = jwt.decode(state, settings.jwt_secret, algorithms=[ALGO])
    except jwt.PyJWTError:
        return RedirectResponse(f"{back}?calendar=expired")
    user = db.get(User, uuid.UUID(payload["sub"]))
    if user is None:
        return RedirectResponse(f"{back}?calendar=error")
    resp = httpx.post(
        GOOGLE_TOKEN_URL,
        data={
            "code": code,
            "client_id": settings.google_client_id,
            "client_secret": settings.google_client_secret,
            "redirect_uri": _redirect_uri(),
            "grant_type": "authorization_code",
        },
        timeout=15,
    )
    if resp.status_code != 200:
        return RedirectResponse(f"{back}?calendar=error")
    data = resp.json()
    user.google_tokens = {
        "access_token": data.get("access_token"),
        "refresh_token": data.get("refresh_token") or (user.google_tokens or {}).get("refresh_token"),
        "expires_at": time.time() + data.get("expires_in", 3600),
    }
    audit.record(db, org_id=user.org_id, user=user, action="calendar.connect", entity="user", entity_id=user.id)
    db.commit()
    return RedirectResponse(f"{back}?calendar=connected")


@router.delete("/integrations/google")
def google_disconnect(user: User = Depends(current_user), db: Session = Depends(get_db)):
    me = db.get(User, user.id)
    me.google_tokens = None
    audit.record(db, org_id=user.org_id, user=user, action="calendar.disconnect", entity="user", entity_id=user.id)
    db.commit()
    return {"ok": True}
