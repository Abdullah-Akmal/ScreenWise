"""Ranked candidate list, candidate detail, decisions, comparison and deletion."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import BaseModel, Field
from sqlalchemy import and_, func, or_, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.deps import current_user, owned, recruiter
from app.models import Application, BookingLink, Candidate, Interview, InterviewType, Job, Organization, Score, User, now_utc
from app.services import audit, scheduling, scoring, storage
from app.workers import tasks

router = APIRouter()

STAGES = ("applied", "shortlisted", "hold", "rejected", "interview")
SORTS = {
    "overall": Score.overall,
    "jd_match": Score.jd_match,
    "criteria_score": Score.criteria_score,
    "quality_score": Score.quality_score,
    "created_at": Application.created_at,
}
# In anonymised mode identity stays hidden until a candidate is shortlisted.
REVEAL_STAGES = ("shortlisted", "interview")


class AppPatch(BaseModel):
    stage: str | None = None
    knockout_override: bool | None = None


class BulkIn(BaseModel):
    ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    action: str  # shortlist | reject | hold
    confirm: bool = False


class InviteIn(BaseModel):
    interview_type_id: uuid.UUID


def is_hidden(org: Organization, app: Application) -> bool:
    return org.anonymised_mode and app.stage not in REVEAL_STAGES


def candidate_out(cand: Candidate, app: Application, hidden: bool) -> dict:
    label = f"Candidate {str(app.id)[:4].upper()}"
    if hidden:
        return {"label": label, "name": None, "email": None, "phone": None, "filename": None, "anonymised": True}
    return {
        "label": cand.name or label,
        "name": cand.name,
        "email": cand.email,
        "phone": cand.phone,
        "filename": cand.cv_filename,
        "anonymised": False,
    }


def score_summary(s: Score | None) -> dict | None:
    if s is None:
        return None
    return {
        "overall": s.overall,
        "jd_match": round(s.jd_match),
        "criteria_score": None if s.criteria_score is None else round(s.criteria_score),
        "quality_score": round(s.quality_score),
        "band": s.band,
        "confidence": s.confidence,
        "knockout_failed": s.knockout_failed,
        "needs_verify": s.needs_verify,
        "missing_skills": s.breakdown.get("missing_skills", []),
        "summary": s.evidence.get("summary", ""),
        "demo": s.model_version.startswith("fake"),
    }


def row_out(app: Application, cand: Candidate, score: Score | None, org: Organization) -> dict:
    return {
        "id": str(app.id),
        "job_id": str(app.job_id),
        "stage": app.stage,
        "status": app.status,
        "error": app.error,
        "source": app.source,
        "knockout_override": app.knockout_override,
        "created_at": app.created_at.isoformat(),
        "candidate": candidate_out(cand, app, is_hidden(org, app)),
        "score": score_summary(score),
    }


def _current_score():
    return and_(Score.application_id == Application.id, Score.is_current)


@router.get("/jobs/{job_id}/applications")
def list_applications(
    job_id: uuid.UUID,
    tab: str = "ranked",  # ranked | knockout | unprocessed | all
    stage: str | None = None,
    min_score: int | None = Query(default=None, ge=0, le=100),
    max_score: int | None = Query(default=None, ge=0, le=100),
    missing_skill: str | None = None,
    q: str | None = None,
    sort: str = "overall",
    order: str = "desc",
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=200),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    job = owned(db, Job, job_id, user)
    org = user.org
    knocked_out = and_(Score.knockout_failed, Application.knockout_override.is_(False))

    base = (
        select(Application, Candidate, Score)
        .join(Candidate, Candidate.id == Application.candidate_id)
        .outerjoin(Score, _current_score())
        .where(Application.job_id == job.id, Application.org_id == user.org_id)
    )
    if tab == "ranked":
        base = base.where(Application.status == "scored", Score.id.is_not(None), ~knocked_out)
    elif tab == "knockout":
        base = base.where(Application.status == "scored", knocked_out)
    elif tab == "unprocessed":
        base = base.where(Application.status != "scored")
    if stage:
        base = base.where(Application.stage == stage)
    if min_score is not None:
        base = base.where(Score.overall >= min_score)
    if max_score is not None:
        base = base.where(Score.overall <= max_score)
    if missing_skill:
        base = base.where(Score.breakdown["missing_skills"].contains([missing_skill]))
    if q and q.strip():
        like = f"%{q.strip()}%"
        if org.anonymised_mode:
            base = base.where(Candidate.redacted_text.ilike(like))
        else:
            base = base.where(or_(Candidate.name.ilike(like), Candidate.email.ilike(like), Candidate.cv_text.ilike(like)))

    total = db.scalar(base.with_only_columns(func.count(Application.id)))
    col = SORTS.get(sort, Score.overall)
    ordering = col.asc().nulls_last() if order == "asc" else col.desc().nulls_last()
    rows = db.execute(base.order_by(ordering, Application.created_at).limit(page_size).offset((page - 1) * page_size)).all()

    tab_counts = db.execute(
        select(
            func.count().filter(Application.status == "scored", Score.id.is_not(None), ~knocked_out),
            func.count().filter(Application.status == "scored", knocked_out),
            func.count().filter(Application.status != "scored"),
        )
        .select_from(Application)
        .outerjoin(Score, _current_score())
        .where(Application.job_id == job.id)
    ).one()
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "tabs": {"ranked": tab_counts[0], "knockout": tab_counts[1], "unprocessed": tab_counts[2]},
        "items": [row_out(a, c, s, org) for a, c, s in rows],
    }


def detail_out(db: Session, app: Application, org: Organization) -> dict:
    cand = app.candidate
    score = db.scalar(select(Score).where(Score.application_id == app.id, Score.is_current))
    hidden = is_hidden(org, app)
    interviews = db.scalars(select(Interview).where(Interview.application_id == app.id).order_by(Interview.start_at.desc())).all()
    link = db.scalar(
        select(BookingLink).where(BookingLink.application_id == app.id).order_by(BookingLink.created_at.desc()).limit(1)
    )
    out = row_out(app, cand, score, org)
    out.update(
        {
            "job": {"id": str(app.job.id), "title": app.job.title, "weights": app.job.weights},
            "profile": cand.parsed_profile,
            # Reviewers in anonymised mode see the redacted text, never the original file.
            "cv": {
                "text": cand.redacted_text if hidden else cand.cv_text,
                "has_file": not hidden,
                "is_pdf": cand.cv_mime == "application/pdf",
            },
            "score_detail": None
            if score is None
            else {
                "breakdown": score.breakdown,
                "evidence": score.evidence,
                "model_version": score.model_version,
                "prompt_version": score.prompt_version,
                "scored_at": score.created_at.isoformat(),
            },
            "score_runs": db.scalar(select(func.count()).select_from(Score).where(Score.application_id == app.id)),
            "interviews": [
                {
                    "id": str(i.id),
                    "start_at": i.start_at.isoformat(),
                    "end_at": i.end_at.isoformat(),
                    "status": i.status,
                    "meet_link": i.meet_link,
                    "type": i.interview_type.name,
                }
                for i in interviews
            ],
            "invite": None
            if link is None
            else {
                "sent_at": link.created_at.isoformat(),
                "expires_at": link.expires_at.isoformat(),
                "booked": link.interview_id is not None,
                "expired": link.interview_id is None and link.expires_at < now_utc(),
                "url": scheduling.booking_url(link),
            },
        }
    )
    return out


@router.get("/applications/{app_id}")
def get_application(app_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    app = owned(db, Application, app_id, user)
    return detail_out(db, app, user.org)


@router.get("/applications/{app_id}/cv")
def get_cv_file(app_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The original CV file. Private: served through the API, never from a public URL."""
    app = owned(db, Application, app_id, user)
    if is_hidden(user.org, app):
        raise HTTPException(403, "The original CV is hidden in anonymised review mode until the candidate is shortlisted")
    cand = app.candidate
    try:
        data = storage.get(cand.cv_file_url)
    except Exception:
        raise HTTPException(404, "The CV file is no longer available")
    audit.record(db, org_id=user.org_id, user=user, action="cv.view", entity="application", entity_id=app.id)
    db.commit()
    return Response(
        data,
        media_type=cand.cv_mime,
        headers={"Content-Disposition": f'inline; filename="cv-{str(app.id)[:8]}{_ext(cand.cv_filename)}"', "Cache-Control": "private, no-store"},
    )


def _ext(filename: str) -> str:
    return "." + filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


def _set_stage(db: Session, app: Application, stage: str, user: User) -> None:
    if stage not in ("applied", "shortlisted", "hold", "rejected"):
        raise HTTPException(422, "Stage must be applied, shortlisted, hold or rejected")
    if app.stage == stage:
        return
    previous = app.stage
    if stage == "rejected":
        booked = db.scalars(select(Interview).where(Interview.application_id == app.id, Interview.status == "booked")).all()
        for iv in booked:
            scheduling.cancel(db, iv, by="recruiter", user=user, notify=True)
        app.rejected_at, app.rejection_email_sent_at = now_utc(), None
    else:
        app.rejected_at = None
    app.stage = stage
    audit.record(db, org_id=app.org_id, user=user, action=f"application.{stage}", entity="application", entity_id=app.id,
                 detail={"from": previous, "to": stage})


@router.patch("/applications/{app_id}")
def patch_application(app_id: uuid.UUID, body: AppPatch, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    """Change stage (shortlist, reject, hold) or override a failed knockout. A human makes every decision."""
    app = owned(db, Application, app_id, user)
    if body.knockout_override is not None and body.knockout_override != app.knockout_override:
        app.knockout_override = body.knockout_override
        score = db.scalar(select(Score).where(Score.application_id == app.id, Score.is_current))
        if score is not None and score.knockout_failed:
            uncapped = score.breakdown.get("uncapped_overall", score.overall)
            score.overall = uncapped if body.knockout_override else min(uncapped, scoring.KNOCKOUT_CAP)
            score.band = scoring.band(score.overall)
        audit.record(db, org_id=app.org_id, user=user, action="application.knockout_override", entity="application",
                     entity_id=app.id, detail={"override": body.knockout_override})
    if body.stage is not None:
        _set_stage(db, app, body.stage, user)
    db.commit()
    return detail_out(db, app, user.org)


@router.post("/applications/bulk")
def bulk_action(body: BulkIn, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    """Bulk shortlist, hold or reject. Rejection needs an explicit confirmation."""
    stage = {"shortlist": "shortlisted", "reject": "rejected", "hold": "hold"}.get(body.action)
    if stage is None:
        raise HTTPException(422, "Action must be shortlist, reject or hold")
    if stage == "rejected" and not body.confirm:
        raise HTTPException(409, f"Confirm that you want to reject {len(body.ids)} candidates")
    apps = db.scalars(select(Application).where(Application.org_id == user.org_id, Application.id.in_(body.ids))).all()
    for app in apps:
        _set_stage(db, app, stage, user)
    db.commit()
    return {"updated": len(apps)}


@router.get("/jobs/{job_id}/compare")
def compare(job_id: uuid.UUID, ids: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Side-by-side comparison of 2-4 candidates."""
    job = owned(db, Job, job_id, user)
    try:
        wanted = [uuid.UUID(x) for x in ids.split(",") if x.strip()]
    except ValueError:
        raise HTTPException(422, "Invalid candidate ids")
    if not 2 <= len(wanted) <= 4:
        raise HTTPException(422, "Pick 2 to 4 candidates to compare")
    apps = db.scalars(
        select(Application).where(Application.org_id == user.org_id, Application.job_id == job.id, Application.id.in_(wanted))
    ).all()
    by_id = {a.id: a for a in apps}
    return {
        "job": {"id": str(job.id), "title": job.title, "scoring_profile": job.scoring_profile},
        "candidates": [detail_out(db, by_id[i], user.org) for i in wanted if i in by_id],
    }


@router.post("/applications/{app_id}/invite")
def invite(app_id: uuid.UUID, body: InviteIn, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    """Send the interview booking link to the candidate."""
    app = owned(db, Application, app_id, user)
    itype = owned(db, InterviewType, body.interview_type_id, user)
    if app.stage == "rejected":
        raise HTTPException(422, "This candidate has been rejected. Change the stage before inviting them.")
    if db.scalar(select(Interview).where(Interview.application_id == app.id, Interview.status == "booked")):
        raise HTTPException(409, "This candidate already has an interview booked")
    try:
        link = scheduling.create_invite(db, app, itype, user)
    except scheduling.BookingError as e:
        raise HTTPException(e.status, str(e))
    db.commit()
    return {"ok": True, "booking_url": scheduling.booking_url(link), "expires_at": link.expires_at.isoformat()}


@router.delete("/candidates/{app_id}")
def delete_candidate(app_id: uuid.UUID, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    """Deletion request: remove the candidate, their CV file and all derived data."""
    app = owned(db, Application, app_id, user)
    cand = app.candidate
    for iv in db.scalars(
        select(Interview).join(Application, Application.id == Interview.application_id)
        .where(Application.candidate_id == cand.id, Interview.status == "booked")
    ).all():
        scheduling.cancel(db, iv, by="recruiter", user=user, notify=True)
    tasks.delete_candidate(db, cand, reason="deletion request", user=user)
    db.commit()
    return {"ok": True}
