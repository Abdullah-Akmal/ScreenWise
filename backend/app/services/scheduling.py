"""Interview invitations, booking, rescheduling and cancellation."""

import secrets
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import Range
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.models import (
    Application,
    BookingLink,
    Interview,
    InterviewerBooking,
    InterviewType,
    Organization,
    User,
)
from app.services import audit, email, slots
from app.services.calendar import CalendarError, get_calendar


class BookingError(Exception):
    def __init__(self, message: str, status: int = 409):
        super().__init__(message)
        self.status = status


def safe_tz(name: str | None, fallback: str = "UTC") -> ZoneInfo:
    try:
        return ZoneInfo(name or fallback)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(fallback)


def fmt_time(dt: datetime, tz_name: str | None) -> str:
    tz = safe_tz(tz_name)
    local = dt.astimezone(tz)
    return f"{local.strftime('%a %d %b %Y, %I:%M %p')} ({tz.key})"


def booking_url(link: BookingLink) -> str:
    return f"{settings.frontend_url}/book/{link.token}"


def context(db: Session, app: Application, itype: InterviewType, link: BookingLink | None, interview: Interview | None, tz: str | None) -> dict:
    org = db.get(Organization, app.org_id)
    url = booking_url(link) if link else ""
    return {
        "candidate_name": app.candidate.name or "there",
        "job_title": app.job.title,
        "company": org.name,
        "interview_name": itype.name,
        "duration": itype.duration_min,
        "booking_url": url,
        "manage_url": url,
        "expires": fmt_time(link.expires_at, tz or org.timezone) if link else "",
        "start_time": fmt_time(interview.start_at, tz or org.timezone) if interview else "",
        "meet_link": (interview.meet_link if interview else None) or "The link will be sent separately",
        "candidate_url": f"{settings.frontend_url}/candidates/{app.id}",
    }


def create_invite(db: Session, app: Application, itype: InterviewType, user: User) -> BookingLink:
    """Create an expiring booking link and email it to the candidate."""
    if not app.candidate.email:
        raise BookingError("This candidate has no email address on file, so an invite cannot be sent.", 422)
    if not slots.interviewers_of(db, itype):
        raise BookingError("This interview type has no interviewers. Add at least one first.", 422)
    # One live link per application: older unused links stop working.
    for old in db.scalars(select(BookingLink).where(BookingLink.application_id == app.id, BookingLink.interview_id.is_(None))):
        old.expires_at = datetime.now(timezone.utc)
    link = BookingLink(
        org_id=app.org_id,
        application_id=app.id,
        interview_type_id=itype.id,
        token=secrets.token_urlsafe(32),
        expires_at=datetime.now(timezone.utc) + timedelta(hours=settings.booking_link_ttl_hours),
        invited_by=user.id,
    )
    db.add(link)
    if app.stage in ("applied", "hold"):
        app.stage = "shortlisted"
    audit.record(db, org_id=app.org_id, user=user, action="interview.invite", entity="application", entity_id=app.id,
                 detail={"interview_type": itype.name})
    db.flush()
    org = db.get(Organization, app.org_id)
    email.send(db, org, app.candidate.email, "invite", context(db, app, itype, link, None, None))
    return link


def current_interview(db: Session, link: BookingLink) -> Interview | None:
    if not link.interview_id:
        return None
    iv = db.get(Interview, link.interview_id)
    return iv if iv and iv.status == "booked" else None


def _release(db: Session, interview: Interview) -> None:
    interview.status = "cancelled"
    db.execute(delete(InterviewerBooking).where(InterviewerBooking.interview_id == interview.id))
    db.flush()


def book(db: Session, token: str, start: datetime, candidate_tz: str | None) -> Interview:
    """Book a slot. If the link already has a booking, this moves it (reschedule).

    Safe under concurrency: the link row is locked, the slot is re-checked, and
    the exclusion constraint on interviewer_bookings rejects any overlap that
    slips through, so two candidates can never hold the same time.
    """
    link = db.scalar(select(BookingLink).where(BookingLink.token == token).with_for_update())
    if link is None:
        raise BookingError("This booking link is not valid.", 404)
    previous = current_interview(db, link)
    now = datetime.now(timezone.utc)
    if previous is None and link.expires_at < now:
        raise BookingError("This booking link has expired. Please ask the recruiter for a new one.", 410)

    app, itype = link.application, link.interview_type
    org = db.get(Organization, link.org_id)
    start = start.astimezone(timezone.utc).replace(second=0, microsecond=0)
    end = start + timedelta(minutes=itype.duration_min)

    if previous is not None:
        _release(db, previous)  # frees the old slot inside this transaction
    if not slots.is_slot_open(db, itype, org, start):
        db.rollback()
        raise BookingError("That time was just taken. Please pick another slot.")

    users = slots.interviewers_of(db, itype)
    organizer = next((u for u in users if u.google_tokens), users[0])
    interview = Interview(
        org_id=link.org_id,
        application_id=app.id,
        interview_type_id=itype.id,
        start_at=start,
        end_at=end,
        organizer_id=organizer.id,
        candidate_timezone=candidate_tz,
    )
    db.add(interview)
    try:
        db.flush()
        for u in users:
            db.add(
                InterviewerBooking(
                    org_id=link.org_id,
                    interview_id=interview.id,
                    interviewer_id=u.id,
                    during=Range(start, end + timedelta(minutes=itype.buffer_min), bounds="[)"),
                )
            )
        db.flush()
    except IntegrityError:
        db.rollback()
        raise BookingError("That time was just taken. Please pick another slot.")

    calendar = get_calendar()
    try:
        event_id, meet_link = calendar.create_event(
            db,
            organizer,
            [app.candidate.email, *[u.email for u in users if u.id != organizer.id]],
            start,
            end,
            f"{itype.name}: {app.candidate.name or 'Candidate'} for {app.job.title}",
            f"Interview booked through ScreenWise.\nReschedule or cancel: {booking_url(link)}",
        )
    except (CalendarError, Exception) as e:
        db.rollback()
        raise BookingError("We could not create the calendar event. Please try again in a moment.", 502) from e

    interview.calendar_event_id, interview.meet_link = event_id, meet_link
    link.used_at, link.interview_id = now, interview.id
    app.stage = "interview"
    audit.record(db, org_id=link.org_id, action="interview.reschedule" if previous else "interview.book",
                 entity="interview", entity_id=interview.id, detail={"start": start.isoformat(), "by": "candidate"})
    old_event = (previous.calendar_event_id, previous.organizer_id) if previous else None
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        calendar.delete_event(db, organizer, event_id)
        raise BookingError("That time was just taken. Please pick another slot.")

    if old_event and old_event[0]:
        try:
            calendar.delete_event(db, db.get(User, old_event[1]) if old_event[1] else None, old_event[0])
        except Exception:
            pass

    ctx = context(db, app, itype, link, interview, candidate_tz)
    attachment = (
        "interview.ics",
        "text/calendar",
        email.ics(str(interview.id), start, end, f"{itype.name} with {org.name}",
                  f"Join: {meet_link or 'link to follow'}\nManage: {booking_url(link)}", meet_link),
    )
    email.send(db, org, app.candidate.email, "confirmation", ctx, [attachment])
    org_ctx = context(db, app, itype, link, interview, org.timezone)
    for u in users:
        email.send(db, org, u.email, "interviewer_notice", org_ctx, [attachment])
    db.commit()
    return interview


def cancel(db: Session, interview: Interview, by: str, user: User | None = None, notify: bool = True) -> None:
    """Cancel a booked interview, free the slot and reopen the booking link."""
    if interview.status != "booked":
        return
    app, itype = interview.application, interview.interview_type
    organizer = db.get(User, interview.organizer_id) if interview.organizer_id else None
    event_id = interview.calendar_event_id
    _release(db, interview)
    link = db.scalar(select(BookingLink).where(BookingLink.interview_id == interview.id))
    if link:
        link.interview_id, link.used_at = None, None
        link.expires_at = datetime.now(timezone.utc) + timedelta(hours=settings.booking_link_ttl_hours)
        link.nudged_at = link.alerted_at = None
    if app.stage == "interview":
        app.stage = "shortlisted"
    audit.record(db, org_id=interview.org_id, user=user, action="interview.cancel", entity="interview",
                 entity_id=interview.id, detail={"by": by})
    db.commit()
    if event_id:
        try:
            get_calendar().delete_event(db, organizer, event_id)
        except Exception:
            pass
    if notify:
        org = db.get(Organization, interview.org_id)
        email.send(db, org, app.candidate.email, "cancelled", context(db, app, itype, link, interview, interview.candidate_timezone))
        db.commit()
