"""Public endpoints: the apply form and the candidate booking page. No login; rate limited."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.jobs import ingest_cv
from app.db import get_db
from app.deps import rate_limit
from app.models import BookingLink, Interview, Job, Organization
from app.services import audit, scheduling, slots
from app.workers import tasks

router = APIRouter()
_email = TypeAdapter(EmailStr)


class BookIn(BaseModel):
    start: datetime
    timezone: str | None = None


class RescheduleIn(BaseModel):
    action: str  # "cancel" | "reschedule"
    start: datetime | None = None
    timezone: str | None = None


def _open_job(db: Session, slug: str) -> Job:
    job = db.scalar(select(Job).where(Job.apply_slug == slug))
    if job is None or job.status != "open" or not job.scoring_profile:
        raise HTTPException(404, "This job is not accepting applications")
    return job


@router.get("/apply/{job_slug}")
def apply_info(job_slug: str, db: Session = Depends(get_db)):
    job = _open_job(db, job_slug)
    org = db.get(Organization, job.org_id)
    return {
        "title": job.title,
        "company": org.name,
        "description": job.jd_text,
        "retention_months": org.retention_months,
    }


@router.post("/apply/{job_slug}", dependencies=[Depends(rate_limit("apply", 10, 600))])
async def apply(
    job_slug: str,
    name: str = Form(..., min_length=2, max_length=200),
    email: str = Form(...),
    phone: str | None = Form(default=None, max_length=40),
    consent: bool = Form(...),
    cv: UploadFile = File(...),
    db: Session = Depends(get_db),
):
    """Public apply form: details, CV upload and a consent checkbox."""
    job = _open_job(db, job_slug)
    if not consent:
        raise HTTPException(422, "Please tick the consent box so we can process your application")
    try:
        email = _email.validate_python(email.strip())
    except ValidationError:
        raise HTTPException(422, "Please enter a valid email address")
    data = await cv.read()
    outcome, app = ingest_cv(
        db, job, (cv.filename or "cv").replace("\\", "/").rsplit("/", 1)[-1], data,
        source="apply_link", name=name.strip(), email=email, phone=(phone or "").strip() or None, consent=True,
    )
    if outcome == "duplicate":
        return {"ok": True, "message": "We already have your application for this job."}
    if outcome != "queued":
        raise HTTPException(422, outcome)
    audit.record(db, org_id=job.org_id, action="application.submitted", entity="application", entity_id=app.id,
                 detail={"source": "apply_link", "consent": True})
    db.commit()
    tasks.process_application.delay(str(app.id))
    return {"ok": True, "message": "Thank you. Your application has been received."}


# ---------------------------------------------------------------- booking


def _link(db: Session, token: str) -> BookingLink:
    link = db.scalar(select(BookingLink).where(BookingLink.token == token))
    if link is None:
        raise HTTPException(404, "This booking link is not valid")
    return link


def _interview_out(iv: Interview) -> dict:
    return {"start_at": iv.start_at.isoformat(), "end_at": iv.end_at.isoformat(), "meet_link": iv.meet_link}


@router.get("/book/{token}", dependencies=[Depends(rate_limit("book-view", 120, 600))])
def booking_page(token: str, db: Session = Depends(get_db)):
    """Available slots for the candidate (UTC; the page shows them in the candidate's time zone)."""
    link = _link(db, token)
    app, itype = link.application, link.interview_type
    org = db.get(Organization, link.org_id)
    booked = scheduling.current_interview(db, link)
    now = datetime.now(timezone.utc)
    expired = booked is None and link.expires_at < now
    past = booked is not None and booked.start_at <= now
    return {
        "company": org.name,
        "job_title": app.job.title,
        "candidate_name": app.candidate.name,
        "interview": {"name": itype.name, "duration_min": itype.duration_min},
        "booked": _interview_out(booked) if booked else None,
        "expired": expired,
        "can_change": booked is not None and not past,
        "slots": [] if expired or past else [s.isoformat() for s in slots.open_slots(db, itype, org)],
    }


@router.post("/book/{token}", dependencies=[Depends(rate_limit("book", 20, 600))])
def book(token: str, body: BookIn, db: Session = Depends(get_db)):
    """Book a slot and create the calendar event."""
    link = _link(db, token)
    if scheduling.current_interview(db, link) is not None:
        raise HTTPException(409, "You already have a booking. Use reschedule to change it.")
    try:
        interview = scheduling.book(db, token, body.start, body.timezone)
    except scheduling.BookingError as e:
        raise HTTPException(e.status, str(e))
    return {"ok": True, "booked": _interview_out(interview)}


@router.post("/book/{token}/reschedule", dependencies=[Depends(rate_limit("book", 20, 600))])
def reschedule(token: str, body: RescheduleIn, db: Session = Depends(get_db)):
    """Move or cancel a booking. The old slot is freed."""
    link = _link(db, token)
    current = scheduling.current_interview(db, link)
    if current is None:
        raise HTTPException(409, "There is no booking to change")
    if current.start_at <= datetime.now(timezone.utc):
        raise HTTPException(409, "This interview has already started")
    if body.action == "cancel":
        scheduling.cancel(db, current, by="candidate")
        return {"ok": True, "booked": None}
    if body.action == "reschedule" and body.start is not None:
        try:
            interview = scheduling.book(db, token, body.start, body.timezone or current.candidate_timezone)
        except scheduling.BookingError as e:
            raise HTTPException(e.status, str(e))
        return {"ok": True, "booked": _interview_out(interview)}
    raise HTTPException(422, "Action must be cancel, or reschedule with a start time")
