"""All database tables. Every table holding customer data carries org_id."""

import uuid
from datetime import datetime, timezone

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, TSTZRANGE, UUID, ExcludeConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.config import settings
from app.db import Base


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def pk() -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


def fk(target: str, **kw) -> Mapped[uuid.UUID]:
    return mapped_column(UUID(as_uuid=True), ForeignKey(target, ondelete="CASCADE"), index=True, **kw)


def org_fk() -> Mapped[uuid.UUID]:
    return fk("organizations.id")


def created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), default=now_utc)


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[uuid.UUID] = pk()
    name: Mapped[str] = mapped_column(String(200))
    plan: Mapped[str] = mapped_column(String(50), default="pilot")
    retention_months: Mapped[int] = mapped_column(Integer, default=12)
    anonymised_mode: Mapped[bool] = mapped_column(Boolean, default=False)
    timezone: Mapped[str] = mapped_column(String(64), default="Asia/Karachi")
    rejection_email_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    rejection_email_delay_hours: Mapped[int] = mapped_column(Integer, default=48)
    email_templates: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = created()


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    email: Mapped[str] = mapped_column(String(320), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(200))
    password_hash: Mapped[str] = mapped_column(String(200))
    role: Mapped[str] = mapped_column(String(20), default="recruiter")  # admin | recruiter | interviewer
    google_tokens: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = created()

    org: Mapped[Organization] = relationship()


class Job(Base):
    __tablename__ = "jobs"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    title: Mapped[str] = mapped_column(String(300))
    jd_text: Mapped[str] = mapped_column(Text)
    scoring_profile: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    weights: Mapped[dict] = mapped_column(
        JSONB, default=lambda: {"jd": 0.50, "criteria": 0.35, "quality": 0.15}
    )
    status: Mapped[str] = mapped_column(String(20), default="open")  # draft | open | closed
    apply_slug: Mapped[str] = mapped_column(String(80), unique=True, index=True)
    rescore_needed: Mapped[bool] = mapped_column(Boolean, default=False)
    profile_model_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    profile_prompt_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    created_at: Mapped[datetime] = created()


class Criterion(Base):
    __tablename__ = "criteria"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    job_id: Mapped[uuid.UUID] = fk("jobs.id")
    text: Mapped[str] = mapped_column(Text)
    type: Mapped[str] = mapped_column(String(20), default="weighted")  # weighted | knockout
    importance: Mapped[int] = mapped_column(Integer, default=3)  # 1-5, weighted only
    created_at: Mapped[datetime] = created()


class Candidate(Base):
    __tablename__ = "candidates"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True)
    phone: Mapped[str | None] = mapped_column(String(60), nullable=True)
    cv_file_url: Mapped[str] = mapped_column(String(500))  # storage key, never a public URL
    cv_filename: Mapped[str] = mapped_column(String(300))
    cv_mime: Mapped[str] = mapped_column(String(100), default="application/octet-stream")
    content_hash: Mapped[str] = mapped_column(String(64), index=True)
    cv_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    redacted_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    parsed_profile: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    profile_model_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    profile_prompt_version: Mapped[str | None] = mapped_column(String(100), nullable=True)
    embedding: Mapped[list[float] | None] = mapped_column(Vector(settings.embed_dim), nullable=True)
    created_at: Mapped[datetime] = created()


class Application(Base):
    __tablename__ = "applications"
    __table_args__ = (UniqueConstraint("job_id", "candidate_id", name="uq_application_job_candidate"),)
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    job_id: Mapped[uuid.UUID] = fk("jobs.id")
    candidate_id: Mapped[uuid.UUID] = fk("candidates.id")
    source: Mapped[str] = mapped_column(String(30), default="upload")  # upload | apply_link
    # applied | shortlisted | hold | rejected | interview
    stage: Mapped[str] = mapped_column(String(20), default="applied", index=True)
    # queued | processing | scored | failed
    status: Mapped[str] = mapped_column(String(20), default="queued", index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    knockout_override: Mapped[bool] = mapped_column(Boolean, default=False)
    consent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_email_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = created()

    candidate: Mapped[Candidate] = relationship()
    job: Mapped[Job] = relationship()


class Score(Base):
    """Every scoring run is kept for audit; is_current marks the one shown."""

    __tablename__ = "scores"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    application_id: Mapped[uuid.UUID] = fk("applications.id")
    jd_match: Mapped[float] = mapped_column(Float)
    criteria_score: Mapped[float | None] = mapped_column(Float, nullable=True)
    quality_score: Mapped[float] = mapped_column(Float)
    overall: Mapped[int] = mapped_column(Integer, index=True)
    band: Mapped[str] = mapped_column(String(30))
    confidence: Mapped[str] = mapped_column(String(10))
    knockout_failed: Mapped[bool] = mapped_column(Boolean, default=False)
    needs_verify: Mapped[bool] = mapped_column(Boolean, default=False)
    breakdown: Mapped[dict] = mapped_column(JSONB)
    evidence: Mapped[dict] = mapped_column(JSONB)
    model_version: Mapped[str] = mapped_column(String(100))
    prompt_version: Mapped[str] = mapped_column(String(100))
    is_current: Mapped[bool] = mapped_column(Boolean, default=True, index=True)
    created_at: Mapped[datetime] = created()


class CriterionResult(Base):
    __tablename__ = "criterion_results"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    score_id: Mapped[uuid.UUID] = fk("scores.id")
    criterion_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), index=True)
    result: Mapped[str] = mapped_column(String(20))
    evidence_quote: Mapped[str | None] = mapped_column(Text, nullable=True)


class InterviewType(Base):
    __tablename__ = "interview_types"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("jobs.id", ondelete="CASCADE"), nullable=True, index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    duration_min: Mapped[int] = mapped_column(Integer, default=30)
    buffer_min: Mapped[int] = mapped_column(Integer, default=15)
    interviewer_ids: Mapped[list] = mapped_column(JSONB, default=list)
    # {"days": [0..6] (Mon=0), "start": "09:00", "end": "17:00"} in the org's time zone
    working_hours: Mapped[dict] = mapped_column(
        JSONB, default=lambda: {"days": [0, 1, 2, 3, 4], "start": "09:00", "end": "17:00"}
    )
    created_at: Mapped[datetime] = created()


class Interview(Base):
    __tablename__ = "interviews"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    application_id: Mapped[uuid.UUID] = fk("applications.id")
    interview_type_id: Mapped[uuid.UUID] = fk("interview_types.id")
    start_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    end_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    meet_link: Mapped[str | None] = mapped_column(String(500), nullable=True)
    calendar_event_id: Mapped[str | None] = mapped_column(String(300), nullable=True)
    organizer_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="booked", index=True)  # booked | cancelled
    candidate_timezone: Mapped[str | None] = mapped_column(String(64), nullable=True)
    reminder_24h_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    reminder_1h_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = created()

    application: Mapped[Application] = relationship()
    interview_type: Mapped[InterviewType] = relationship()


class InterviewerBooking(Base):
    """One row per interviewer per booked interview.

    The exclusion constraint makes double-booking impossible at the database
    level: two rows for the same interviewer can never have overlapping ranges,
    whatever the application code does under concurrency.
    """

    __tablename__ = "interviewer_bookings"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    interview_id: Mapped[uuid.UUID] = fk("interviews.id")
    interviewer_id: Mapped[uuid.UUID] = fk("users.id")
    during = mapped_column(TSTZRANGE, nullable=False)  # [start, end + buffer)

    __table_args__ = (
        ExcludeConstraint(
            ("interviewer_id", "="),
            ("during", "&&"),
            name="no_overlapping_interviewer_bookings",
            using="gist",
        ),
    )


class BookingLink(Base):
    __tablename__ = "booking_links"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    application_id: Mapped[uuid.UUID] = fk("applications.id")
    interview_type_id: Mapped[uuid.UUID] = fk("interview_types.id")
    token: Mapped[str] = mapped_column(String(100), unique=True, index=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    interview_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("interviews.id", ondelete="SET NULL"), nullable=True
    )
    invited_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    nudged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    alerted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = created()

    application: Mapped[Application] = relationship()
    interview_type: Mapped[InterviewType] = relationship()


class Feedback(Base):
    """Interviewer scorecards (v2). Table exists so the schema is stable."""

    __tablename__ = "feedback"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    interview_id: Mapped[uuid.UUID] = fk("interviews.id")
    interviewer_id: Mapped[uuid.UUID] = fk("users.id")
    rating: Mapped[int | None] = mapped_column(Integer, nullable=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    recommendation: Mapped[str | None] = mapped_column(String(30), nullable=True)
    created_at: Mapped[datetime] = created()


class PilotFeedback(Base):
    __tablename__ = "pilot_feedback"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    user_id: Mapped[uuid.UUID] = fk("users.id")
    category: Mapped[str] = mapped_column(String(30))
    rating: Mapped[int] = mapped_column(Integer)
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = created()


class EmailLog(Base):
    __tablename__ = "email_log"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    to: Mapped[str] = mapped_column(String(320))
    template: Mapped[str] = mapped_column(String(60))
    subject: Mapped[str] = mapped_column(String(400), default="")
    status: Mapped[str] = mapped_column(String(20))  # sent | failed
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    sent_at: Mapped[datetime] = created()


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[uuid.UUID] = pk()
    org_id: Mapped[uuid.UUID] = org_fk()
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    action: Mapped[str] = mapped_column(String(80), index=True)
    entity: Mapped[str] = mapped_column(String(40))
    entity_id: Mapped[str | None] = mapped_column(String(80), nullable=True)
    detail: Mapped[dict] = mapped_column(JSONB, default=dict)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now_utc, index=True)


Index("ix_scores_current_app", Score.application_id, unique=True, postgresql_where=text("is_current"))
