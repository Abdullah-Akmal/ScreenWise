"""Background jobs. Heavy work (parsing, scoring, emails) never runs inside a web request."""

import logging
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.db import SessionLocal
from app.models import (
    Application,
    BookingLink,
    Candidate,
    Interview,
    Job,
    Organization,
    User,
)
from app.services import audit, email, pipeline, scheduling, storage
from app.workers.celery_app import celery

log = logging.getLogger(__name__)


@celery.task(autoretry_for=(), max_retries=0)
def process_application(application_id: str) -> None:
    with SessionLocal() as db:
        pipeline.process_application(db, uuid.UUID(application_id))


@celery.task
def rescore_application(application_id: str) -> None:
    with SessionLocal() as db:
        pipeline.rescore_application(db, uuid.UUID(application_id))


@celery.task
def rescore_job(job_id: str) -> int:
    """Queue a re-evaluation for every parsed CV of a job, so everyone is judged by the same rules."""
    with SessionLocal() as db:
        job = db.get(Job, uuid.UUID(job_id))
        if job is None:
            return 0
        apps = db.scalars(
            select(Application)
            .join(Candidate, Candidate.id == Application.candidate_id)
            .where(Application.job_id == job.id, Candidate.parsed_profile.is_not(None))
        ).all()
        for a in apps:
            a.status = "queued"
        job.rescore_needed = False
        db.commit()
        ids = [str(a.id) for a in apps]
    for app_id in ids:
        rescore_application.delay(app_id)
    return len(ids)


@celery.task
def send_reminders() -> int:
    """24-hour and 1-hour reminders for booked interviews."""
    now = datetime.now(timezone.utc)
    sent = 0
    with SessionLocal() as db:
        upcoming = db.scalars(
            select(Interview).where(
                Interview.status == "booked", Interview.start_at > now, Interview.start_at <= now + timedelta(hours=24)
            )
        ).all()
        for iv in upcoming:
            until = iv.start_at - now
            template = None
            if until <= timedelta(hours=1) and iv.reminder_1h_sent_at is None:
                template, iv.reminder_1h_sent_at = "reminder_1h", now
                iv.reminder_24h_sent_at = iv.reminder_24h_sent_at or now
            elif until > timedelta(hours=1) and iv.reminder_24h_sent_at is None:
                template, iv.reminder_24h_sent_at = "reminder_24h", now
            if template:
                link = db.scalar(select(BookingLink).where(BookingLink.interview_id == iv.id))
                org = db.get(Organization, iv.org_id)
                ctx = scheduling.context(db, iv.application, iv.interview_type, link, iv, iv.candidate_timezone)
                email.send(db, org, iv.application.candidate.email, template, ctx)
                sent += 1
        db.commit()
    return sent


@celery.task
def booking_followups() -> int:
    """No booking after 48 hours: remind the candidate. After 96 hours: alert the recruiter."""
    now = datetime.now(timezone.utc)
    done = 0
    with SessionLocal() as db:
        pending = db.scalars(
            select(BookingLink).where(
                BookingLink.interview_id.is_(None),
                BookingLink.used_at.is_(None),
                BookingLink.expires_at > now,
                BookingLink.created_at <= now - timedelta(hours=48),
            )
        ).all()
        for link in pending:
            app = link.application
            if app.stage == "rejected":
                continue
            org = db.get(Organization, link.org_id)
            ctx = scheduling.context(db, app, link.interview_type, link, None, None)
            if link.nudged_at is None:
                email.send(db, org, app.candidate.email, "booking_nudge", ctx)
                link.nudged_at = now
                done += 1
            elif link.alerted_at is None and link.created_at <= now - timedelta(hours=96):
                recruiter = db.get(User, link.invited_by) if link.invited_by else None
                if recruiter:
                    email.send(db, org, recruiter.email, "recruiter_alert", ctx)
                link.alerted_at = now
                done += 1
        db.commit()
    return done


@celery.task
def send_rejection_emails() -> int:
    """Optional, delayed rejection emails for organizations that have turned them on."""
    now = datetime.now(timezone.utc)
    sent = 0
    with SessionLocal() as db:
        for org in db.scalars(select(Organization).where(Organization.rejection_email_enabled)):
            cutoff = now - timedelta(hours=org.rejection_email_delay_hours)
            apps = db.scalars(
                select(Application).where(
                    Application.org_id == org.id,
                    Application.stage == "rejected",
                    Application.rejected_at.is_not(None),
                    Application.rejected_at <= cutoff,
                    Application.rejection_email_sent_at.is_(None),
                )
            ).all()
            for app in apps:
                ctx = {"candidate_name": app.candidate.name or "there", "job_title": app.job.title, "company": org.name}
                email.send(db, org, app.candidate.email, "rejection", ctx)
                app.rejection_email_sent_at = now
                sent += 1
        db.commit()
    return sent


def delete_candidate(db, cand: Candidate, reason: str, user: User | None = None) -> None:
    """Remove a candidate, their CV file and everything derived from it."""
    try:
        storage.delete(cand.cv_file_url)
    except FileNotFoundError:
        pass
    except Exception as e:
        log.exception("Could not delete CV file %s", cand.cv_file_url)
        raise RuntimeError("Candidate file could not be deleted; database records were retained.") from e
    audit.record(db, org_id=cand.org_id, user=user, action="candidate.delete", entity="candidate", entity_id=cand.id,
                 detail={"reason": reason})
    db.delete(cand)  # applications, scores, interviews and links cascade


@celery.task
def retention_cleanup() -> int:
    """Delete candidate data older than each organization's retention period."""
    now = datetime.now(timezone.utc)
    removed = 0
    with SessionLocal() as db:
        for org in db.scalars(select(Organization)):
            cutoff = now - timedelta(days=30 * max(org.retention_months, 1))
            old = db.scalars(select(Candidate).where(Candidate.org_id == org.id, Candidate.created_at < cutoff)).all()
            for cand in old:
                delete_candidate(db, cand, reason=f"retention period of {org.retention_months} months")
                removed += 1
        db.commit()
    return removed
