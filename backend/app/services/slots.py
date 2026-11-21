"""Open interview slots from working hours, calendars and existing bookings."""

import uuid
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models import Interview, InterviewerBooking, InterviewType, Organization, User
from app.services.calendar import Interval, get_calendar


def _hhmm(value: str, default: time) -> time:
    try:
        h, m = value.split(":")
        return time(int(h), int(m))
    except (ValueError, AttributeError):
        return default


def interviewers_of(db: Session, itype: InterviewType) -> list[User]:
    ids = [uuid.UUID(str(i)) for i in itype.interviewer_ids or []]
    if not ids:
        return []
    return list(db.scalars(select(User).where(User.id.in_(ids), User.org_id == itype.org_id)))


def busy_intervals(db: Session, users: list[User], start: datetime, end: datetime) -> dict[uuid.UUID, list[Interval]]:
    """Per interviewer: ScreenWise bookings plus their calendar's busy times."""
    out: dict[uuid.UUID, list[Interval]] = {u.id: [] for u in users}
    if not users:
        return out
    rows = db.execute(
        select(InterviewerBooking.interviewer_id, Interview.start_at, Interview.end_at)
        .join(Interview, Interview.id == InterviewerBooking.interview_id)
        .where(
            InterviewerBooking.interviewer_id.in_([u.id for u in users]),
            Interview.status == "booked",
            Interview.end_at > start,
            Interview.start_at < end,
        )
    ).all()
    for interviewer_id, s, e in rows:
        out[interviewer_id].append((s, e))
    calendar = get_calendar()
    for u in users:
        out[u.id].extend(calendar.busy(db, u, start, end))
    return out


def _is_free(busy: list[Interval], start: datetime, end: datetime, buffer: timedelta) -> bool:
    lo, hi = start - buffer, end + buffer
    return all(e <= lo or s >= hi for s, e in busy)


def open_slots(db: Session, itype: InterviewType, org: Organization, now: datetime | None = None) -> list[datetime]:
    """Slot start times (UTC) over the next days when every interviewer is free."""
    users = interviewers_of(db, itype)
    if not users:
        return []
    now = now or datetime.now(timezone.utc)
    tz = ZoneInfo(org.timezone or "UTC")
    hours = itype.working_hours or {}
    days = set(hours.get("days", [0, 1, 2, 3, 4]))
    day_start = _hhmm(hours.get("start"), time(9, 0))
    day_end = _hhmm(hours.get("end"), time(17, 0))
    duration = timedelta(minutes=itype.duration_min)
    buffer = timedelta(minutes=itype.buffer_min)
    step = timedelta(minutes=settings.slot_step_min)
    earliest = now + timedelta(hours=settings.slot_min_notice_hours)
    horizon = now + timedelta(days=settings.slot_days_ahead)

    busy = busy_intervals(db, users, now - buffer, horizon + duration + buffer)
    slots: list[datetime] = []
    local_day = now.astimezone(tz).date()
    for offset in range(settings.slot_days_ahead + 1):
        day = local_day + timedelta(days=offset)
        if day.weekday() not in days:
            continue
        cursor = datetime.combine(day, day_start, tzinfo=tz)
        closing = datetime.combine(day, day_end, tzinfo=tz)
        while cursor + duration <= closing:
            start_utc = cursor.astimezone(timezone.utc)
            end_utc = start_utc + duration
            if earliest <= start_utc <= horizon and all(_is_free(busy[u.id], start_utc, end_utc, buffer) for u in users):
                slots.append(start_utc)
            cursor += step
    return slots


def is_slot_open(db: Session, itype: InterviewType, org: Organization, start: datetime) -> bool:
    """Re-check a single slot at booking time."""
    target = start.astimezone(timezone.utc).replace(microsecond=0)
    return any(s == target for s in open_slots(db, itype, org))
