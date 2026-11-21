"""Transactional email: templates, delivery and the email log."""

import logging
import smtplib
from collections import defaultdict
from datetime import datetime, timezone
from email.message import EmailMessage

from sqlalchemy.orm import Session

from app.config import settings
from app.models import EmailLog, Organization

log = logging.getLogger(__name__)

# Sent messages when EMAIL_BACKEND=memory (tests).
OUTBOX: list[dict] = []

DEFAULT_TEMPLATES: dict[str, dict[str, str]] = {
    "invite": {
        "subject": "Interview invitation: {job_title} at {company}",
        "body": (
            "Hi {candidate_name},\n\n"
            "Thank you for applying for {job_title} at {company}. We would like to invite you to a "
            "{interview_name} ({duration} minutes).\n\n"
            "Please pick a time that suits you:\n{booking_url}\n\n"
            "This link expires on {expires}.\n\n"
            "Best regards,\n{company}"
        ),
    },
    "confirmation": {
        "subject": "Confirmed: {interview_name} for {job_title} on {start_time}",
        "body": (
            "Hi {candidate_name},\n\n"
            "Your {interview_name} for {job_title} at {company} is confirmed.\n\n"
            "When: {start_time}\nDuration: {duration} minutes\nJoin: {meet_link}\n\n"
            "A calendar file is attached. Need to change it? Reschedule or cancel here:\n{manage_url}\n\n"
            "Best regards,\n{company}"
        ),
    },
    "interviewer_notice": {
        "subject": "Interview booked: {candidate_name} for {job_title} on {start_time}",
        "body": (
            "{candidate_name} booked a {interview_name} for {job_title}.\n\n"
            "When: {start_time}\nDuration: {duration} minutes\nJoin: {meet_link}\n\n"
            "Candidate profile: {candidate_url}"
        ),
    },
    "reminder_24h": {
        "subject": "Reminder: your interview for {job_title} is tomorrow",
        "body": (
            "Hi {candidate_name},\n\n"
            "A reminder that your {interview_name} with {company} is on {start_time}.\n\n"
            "Join: {meet_link}\nReschedule or cancel: {manage_url}\n\n"
            "Best regards,\n{company}"
        ),
    },
    "reminder_1h": {
        "subject": "Starting soon: your interview for {job_title}",
        "body": (
            "Hi {candidate_name},\n\n"
            "Your {interview_name} with {company} starts at {start_time}.\n\nJoin: {meet_link}\n\n"
            "Best regards,\n{company}"
        ),
    },
    "cancelled": {
        "subject": "Cancelled: {interview_name} for {job_title}",
        "body": (
            "Hi {candidate_name},\n\n"
            "Your {interview_name} for {job_title} on {start_time} has been cancelled.\n\n"
            "You can pick a new time here:\n{manage_url}\n\n"
            "Best regards,\n{company}"
        ),
    },
    "booking_nudge": {
        "subject": "Still interested? Pick a time for your {job_title} interview",
        "body": (
            "Hi {candidate_name},\n\n"
            "We invited you to a {interview_name} for {job_title} at {company} but have not seen a booking yet.\n\n"
            "Pick a time here:\n{booking_url}\n\n"
            "Best regards,\n{company}"
        ),
    },
    "recruiter_alert": {
        "subject": "No booking after 4 days: {candidate_name} for {job_title}",
        "body": (
            "{candidate_name} was invited to a {interview_name} for {job_title} four days ago and has not booked.\n\n"
            "Candidate profile: {candidate_url}"
        ),
    },
    "rejection": {
        "subject": "Your application for {job_title} at {company}",
        "body": (
            "Hi {candidate_name},\n\n"
            "Thank you for applying for {job_title} at {company} and for the time you put into your application.\n\n"
            "After careful review we will not be moving forward this time. We wish you the best in your search "
            "and would welcome an application for future roles.\n\n"
            "Best regards,\n{company}"
        ),
    },
}


def template_for(org: Organization, name: str) -> dict[str, str]:
    override = (org.email_templates or {}).get(name) or {}
    base = DEFAULT_TEMPLATES[name]
    return {"subject": override.get("subject") or base["subject"], "body": override.get("body") or base["body"]}


def _fill(text: str, context: dict) -> str:
    return text.format_map(defaultdict(str, {k: "" if v is None else v for k, v in context.items()}))


def _deliver(to: str, subject: str, body: str, attachments: list[tuple[str, str, bytes]]) -> None:
    if settings.email_backend == "memory":
        OUTBOX.append({"to": to, "subject": subject, "body": body, "attachments": [a[0] for a in attachments]})
        return
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = settings.email_from, to, subject
    msg.set_content(body)
    for filename, mime, data in attachments:
        maintype, _, subtype = mime.partition("/")
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=filename)
    with smtplib.SMTP(settings.smtp_host, settings.smtp_port, timeout=15) as smtp:
        if settings.smtp_tls:
            smtp.starttls()
        if settings.smtp_user:
            smtp.login(settings.smtp_user, settings.smtp_password)
        smtp.send_message(msg)


def send(
    db: Session,
    org: Organization,
    to: str | None,
    template: str,
    context: dict,
    attachments: list[tuple[str, str, bytes]] | None = None,
) -> bool:
    """Render and send one email, and log the outcome. Never raises."""
    if not to:
        return False
    tpl = template_for(org, template)
    try:
        subject = _fill(tpl["subject"], context)
        body = _fill(tpl["body"], context)
    except (ValueError, IndexError) as e:  # a broken custom template falls back to the default
        log.warning("Custom template %s is invalid (%s); using the default", template, e)
        subject = _fill(DEFAULT_TEMPLATES[template]["subject"], context)
        body = _fill(DEFAULT_TEMPLATES[template]["body"], context)
    status, error = "sent", None
    try:
        _deliver(to, subject, body, attachments or [])
    except Exception as e:
        status, error = "failed", str(e)[:500]
        log.warning("Email to %s failed: %s", to, e)
    db.add(EmailLog(org_id=org.id, to=to, template=template, subject=subject[:400], status=status, error=error))
    return status == "sent"


def ics(uid: str, start: datetime, end: datetime, summary: str, description: str, location: str | None) -> bytes:
    """A minimal calendar file for the confirmation email."""

    def stamp(dt: datetime) -> str:
        return dt.astimezone(timezone.utc).strftime("%Y%m%dT%H%M%SZ")

    def esc(s: str) -> str:
        return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//ScreenWise//Interview//EN",
        "METHOD:PUBLISH",
        "BEGIN:VEVENT",
        f"UID:{uid}@screenwise",
        f"DTSTAMP:{stamp(datetime.now(timezone.utc))}",
        f"DTSTART:{stamp(start)}",
        f"DTEND:{stamp(end)}",
        f"SUMMARY:{esc(summary)}",
        f"DESCRIPTION:{esc(description)}",
        *([f"LOCATION:{esc(location)}"] if location else []),
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return ("\r\n".join(lines) + "\r\n").encode()
