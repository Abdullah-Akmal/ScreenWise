"""Jobs, scoring profiles, hiring criteria, CV upload and re-scoring."""

import hashlib
import re
import secrets
import uuid

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import get_db
from app.deps import current_user, owned, recruiter, scoped
from app.models import Application, Candidate, Criterion, Interview, Job, User
from app.schemas.ai import ScoringProfile
from app.services import audit, llm, pipeline, storage
from app.services.criteria_guard import protected_attributes
from app.services.extract_text import SUPPORTED_EXT, ExtractionError, ext_of, mime_of, unzip_cvs
from app.workers import tasks

router = APIRouter()


class JobIn(BaseModel):
    jd_text: str = Field(min_length=30, max_length=30_000)
    title: str | None = Field(default=None, max_length=300)


class JobPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    status: str | None = None


class Weights(BaseModel):
    jd: float = Field(ge=0, le=1)
    criteria: float = Field(ge=0, le=1)
    quality: float = Field(ge=0, le=1)


class ProfileIn(BaseModel):
    scoring_profile: ScoringProfile
    weights: Weights | None = None


class CriterionIn(BaseModel):
    text: str = Field(min_length=3, max_length=500)
    type: str = "weighted"
    importance: int = Field(default=3, ge=1, le=5)


def slugify(title: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50] or "job"
    return f"{base}-{secrets.token_hex(3)}"


def job_out(job: Job, counts: dict | None = None) -> dict:
    return {
        "id": str(job.id),
        "title": job.title,
        "jd_text": job.jd_text,
        "scoring_profile": job.scoring_profile,
        "weights": job.weights,
        "status": job.status,
        "apply_slug": job.apply_slug,
        "apply_url": f"{settings.frontend_url}/apply/{job.apply_slug}",
        "rescore_needed": job.rescore_needed,
        "created_at": job.created_at.isoformat(),
        "counts": counts or {},
    }


def criterion_out(c: Criterion) -> dict:
    return {"id": str(c.id), "text": c.text, "type": c.type, "importance": c.importance}


def _counts(db: Session, user: User) -> dict[uuid.UUID, dict]:
    out: dict[uuid.UUID, dict] = {}
    rows = db.execute(
        select(Application.job_id, Application.status, Application.stage, func.count())
        .where(Application.org_id == user.org_id)
        .group_by(Application.job_id, Application.status, Application.stage)
    ).all()
    for job_id, status, stage, n in rows:
        c = out.setdefault(job_id, {"received": 0, "processed": 0, "failed": 0, "shortlisted": 0, "interviews": 0})
        c["received"] += n
        if status == "scored":
            c["processed"] += n
        if status == "failed":
            c["failed"] += n
        if stage in ("shortlisted", "interview"):
            c["shortlisted"] += n
    booked = db.execute(
        select(Application.job_id, func.count())
        .join(Interview, Interview.application_id == Application.id)
        .where(Application.org_id == user.org_id, Interview.status == "booked")
        .group_by(Application.job_id)
    ).all()
    for job_id, n in booked:
        out.setdefault(job_id, {"received": 0, "processed": 0, "failed": 0, "shortlisted": 0, "interviews": 0})["interviews"] = n
    return out


def _parse_jd(job: Job) -> None:
    res = llm.run("parse_jd", ScoringProfile, {"jd_text": job.jd_text})
    job.scoring_profile = res.data.model_dump()
    job.profile_model_version, job.profile_prompt_version = res.model_version, res.prompt_version


# ------------------------------------------------------------------ jobs


@router.post("/jobs")
def create_job(body: JobIn, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    first_line = next((ln.strip() for ln in body.jd_text.splitlines() if ln.strip()), "Untitled role")
    title = (body.title or first_line)[:300]
    job = Job(org_id=user.org_id, title=title, jd_text=body.jd_text, apply_slug=slugify(title), created_by=user.id)
    db.add(job)
    db.flush()
    audit.record(db, org_id=user.org_id, user=user, action="job.create", entity="job", entity_id=job.id, detail={"title": title})
    db.commit()
    return job_out(job)


@router.get("/jobs")
def list_jobs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    counts = _counts(db, user)
    jobs = db.scalars(scoped(Job, user).order_by(Job.created_at.desc())).all()
    return [job_out(j, counts.get(j.id)) for j in jobs]


@router.get("/jobs/{job_id}")
def get_job(job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = owned(db, Job, job_id, user)
    criteria = db.scalars(select(Criterion).where(Criterion.job_id == job.id).order_by(Criterion.created_at)).all()
    return {**job_out(job, _counts(db, user).get(job.id)), "criteria": [criterion_out(c) for c in criteria]}


@router.patch("/jobs/{job_id}")
def patch_job(job_id: uuid.UUID, body: JobPatch, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    job = owned(db, Job, job_id, user)
    if body.status is not None:
        if body.status not in ("draft", "open", "closed"):
            raise HTTPException(422, "Status must be draft, open or closed")
        job.status = body.status
    if body.title:
        job.title = body.title.strip()
    audit.record(db, org_id=user.org_id, user=user, action="job.update", entity="job", entity_id=job.id,
                 detail=body.model_dump(exclude_none=True))
    db.commit()
    return job_out(job)


@router.post("/jobs/{job_id}/parse-jd")
def parse_jd(job_id: uuid.UUID, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    """Run AI JD parsing and return the draft scoring profile for the recruiter to review."""
    job = owned(db, Job, job_id, user)
    try:
        _parse_jd(job)
    except llm.LLMError as e:
        raise HTTPException(502, str(e))
    if job.scoring_profile.get("title") and job.title == next(
        (ln.strip() for ln in job.jd_text.splitlines() if ln.strip()), ""
    )[:300]:
        job.title = job.scoring_profile["title"][:300]
    db.commit()
    return job_out(job)


@router.put("/jobs/{job_id}/profile")
def save_profile(job_id: uuid.UUID, body: ProfileIn, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    """Save the edited scoring profile and weights. Changing the profile re-scores every CV."""
    job = owned(db, Job, job_id, user)
    new_profile = body.scoring_profile.model_dump()
    profile_changed = new_profile != job.scoring_profile
    weights_changed = False
    if body.weights is not None:
        w = body.weights.model_dump()
        if sum(w.values()) <= 0:
            raise HTTPException(422, "At least one weight must be above zero")
        total = sum(w.values())
        w = {k: round(v / total, 4) for k, v in w.items()}
        weights_changed = w != job.weights
        job.weights = w
    job.scoring_profile = new_profile
    job.title = body.scoring_profile.title[:300] or job.title
    audit.record(db, org_id=user.org_id, user=user, action="job.profile.update", entity="job", entity_id=job.id,
                 detail={"profile_changed": profile_changed, "weights_changed": weights_changed})
    rescored = 0
    if profile_changed:
        job.rescore_needed = True
    elif weights_changed:
        rescored = pipeline.reweight_job(db, job)  # arithmetic only, no AI call
    db.commit()
    if profile_changed:
        tasks.rescore_job.delay(str(job.id))
    db.refresh(job)
    return {**job_out(job), "rescoring": profile_changed, "reweighted": rescored}


@router.post("/jobs/{job_id}/rescore")
def rescore(job_id: uuid.UUID, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    job = owned(db, Job, job_id, user)
    if not job.scoring_profile:
        raise HTTPException(422, "Review the job requirements before scoring")
    audit.record(db, org_id=user.org_id, user=user, action="job.rescore", entity="job", entity_id=job.id)
    db.commit()
    tasks.rescore_job.delay(str(job.id))
    return {"ok": True}


# -------------------------------------------------------------- criteria


def _check_criterion(body: CriterionIn) -> None:
    if body.type not in ("weighted", "knockout"):
        raise HTTPException(422, "Type must be weighted or knockout")
    flagged = protected_attributes(body.text)
    if flagged:
        raise HTTPException(
            422,
            f"This criterion mentions {', '.join(flagged)}. Hiring criteria cannot use protected attributes. "
            "Describe the skill or experience the role needs instead.",
        )


@router.get("/jobs/{job_id}/criteria")
def list_criteria(job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = owned(db, Job, job_id, user)
    rows = db.scalars(select(Criterion).where(Criterion.job_id == job.id).order_by(Criterion.created_at)).all()
    return [criterion_out(c) for c in rows]


@router.post("/jobs/{job_id}/criteria")
def add_criterion(job_id: uuid.UUID, body: CriterionIn, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    job = owned(db, Job, job_id, user)
    _check_criterion(body)
    c = Criterion(org_id=user.org_id, job_id=job.id, text=body.text.strip(), type=body.type, importance=body.importance)
    db.add(c)
    job.rescore_needed = _has_scored(db, job)
    db.flush()
    audit.record(db, org_id=user.org_id, user=user, action="criterion.add", entity="criterion", entity_id=c.id,
                 detail={"text": c.text, "type": c.type, "importance": c.importance})
    db.commit()
    return criterion_out(c)


@router.put("/criteria/{criterion_id}")
def update_criterion(criterion_id: uuid.UUID, body: CriterionIn, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    c = owned(db, Criterion, criterion_id, user)
    _check_criterion(body)
    c.text, c.type, c.importance = body.text.strip(), body.type, body.importance
    job = db.get(Job, c.job_id)
    job.rescore_needed = _has_scored(db, job)
    audit.record(db, org_id=user.org_id, user=user, action="criterion.update", entity="criterion", entity_id=c.id,
                 detail={"text": c.text, "type": c.type, "importance": c.importance})
    db.commit()
    return criterion_out(c)


@router.delete("/criteria/{criterion_id}")
def delete_criterion(criterion_id: uuid.UUID, user: User = Depends(recruiter), db: Session = Depends(get_db)):
    c = owned(db, Criterion, criterion_id, user)
    job = db.get(Job, c.job_id)
    job.rescore_needed = _has_scored(db, job)
    audit.record(db, org_id=user.org_id, user=user, action="criterion.delete", entity="criterion", entity_id=c.id, detail={"text": c.text})
    db.delete(c)
    db.commit()
    return {"ok": True}


def _has_scored(db: Session, job: Job) -> bool:
    return bool(db.scalar(select(func.count()).select_from(Application).where(Application.job_id == job.id, Application.status == "scored")))


# ------------------------------------------------------------- CV upload


def ingest_cv(
    db: Session,
    job: Job,
    filename: str,
    data: bytes,
    source: str,
    name: str | None = None,
    email: str | None = None,
    phone: str | None = None,
    consent: bool = False,
) -> tuple[str, Application | None]:
    """Store one CV and create its application. Returns (outcome, application).

    Outcomes: "queued", "duplicate" (same file already applied to this job) or
    a rejection reason. An unchanged CV reuses its candidate row, so it is never
    parsed twice.
    """
    from app.models import now_utc

    if ext_of(filename) not in SUPPORTED_EXT | {".doc"}:
        return f"Unsupported file type '{ext_of(filename) or 'unknown'}'. Upload PDF or DOCX.", None
    if len(data) > settings.max_file_mb * 1024 * 1024:
        return f"File is larger than {settings.max_file_mb} MB.", None
    if not data:
        return "The file is empty.", None

    digest = hashlib.sha256(data).hexdigest()
    cand = db.scalar(select(Candidate).where(Candidate.org_id == job.org_id, Candidate.content_hash == digest))
    if cand is not None:
        existing = db.scalar(select(Application).where(Application.job_id == job.id, Application.candidate_id == cand.id))
        if existing is not None:
            return "duplicate", existing
    else:
        key = f"{job.org_id}/{uuid.uuid4().hex}{ext_of(filename)}"
        storage.put(key, data, mime_of(filename))
        cand = Candidate(
            org_id=job.org_id,
            name=name,
            email=email.lower() if email else None,
            phone=phone,
            cv_file_url=key,
            cv_filename=filename[:300],
            cv_mime=mime_of(filename),
            content_hash=digest,
        )
        db.add(cand)
        db.flush()
    app = Application(
        org_id=job.org_id,
        job_id=job.id,
        candidate_id=cand.id,
        source=source,
        consent_at=now_utc() if consent else None,
    )
    db.add(app)
    db.flush()
    return "queued", app


@router.post("/jobs/{job_id}/cvs")
async def upload_cvs(
    job_id: uuid.UUID,
    files: list[UploadFile] = File(...),
    user: User = Depends(recruiter),
    db: Session = Depends(get_db),
):
    """Upload one or many CVs (or a ZIP of CVs). Processing happens in the background."""
    job = owned(db, Job, job_id, user)
    if not job.scoring_profile:
        raise HTTPException(422, "Review the job requirements before uploading CVs")

    items: list[tuple[str, bytes]] = []
    results: list[dict] = []
    for f in files:
        data = await f.read()
        fname = (f.filename or "cv").replace("\\", "/").rsplit("/", 1)[-1]
        if ext_of(fname) == ".zip":
            if len(data) > settings.max_file_mb * 1024 * 1024:
                results.append({
                    "filename": fname,
                    "outcome": "rejected",
                    "reason": f"File is larger than {settings.max_file_mb} MB.",
                })
                continue
            try:
                items.extend(unzip_cvs(data, settings.max_upload_files))
            except ExtractionError as e:
                results.append({"filename": fname, "outcome": "rejected", "reason": str(e)})
        else:
            items.append((fname, data))
    if len(items) > settings.max_upload_files:
        raise HTTPException(413, f"Upload at most {settings.max_upload_files} files at a time")

    queued: list[str] = []
    for fname, data in items:
        outcome, app = ingest_cv(db, job, fname, data, source="upload")
        if outcome == "queued":
            queued.append(str(app.id))
            results.append({"filename": fname, "outcome": "queued", "application_id": str(app.id)})
        elif outcome == "duplicate":
            results.append({"filename": fname, "outcome": "duplicate", "reason": "This CV was already uploaded to this job."})
        else:
            results.append({"filename": fname, "outcome": "rejected", "reason": outcome})
    audit.record(db, org_id=user.org_id, user=user, action="cv.upload", entity="job", entity_id=job.id,
                 detail={"queued": len(queued), "files": len(results)})
    db.commit()
    for app_id in queued:
        tasks.process_application.delay(app_id)
    return {"queued": len(queued), "results": results}


@router.get("/processing/status")
def processing_status(job_id: uuid.UUID, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Live progress of CV processing for a job."""
    job = owned(db, Job, job_id, user)
    rows = db.execute(
        select(Application.status, func.count()).where(Application.job_id == job.id).group_by(Application.status)
    ).all()
    by = {status: n for status, n in rows}
    total = sum(by.values())
    done = by.get("scored", 0) + by.get("failed", 0)
    return {
        "total": total,
        "queued": by.get("queued", 0),
        "processing": by.get("processing", 0),
        "scored": by.get("scored", 0),
        "failed": by.get("failed", 0),
        "done": done,
        "in_progress": total - done > 0,
        "rescore_needed": job.rescore_needed,
    }
