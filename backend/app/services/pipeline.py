"""The CV pipeline: text -> profile -> redaction -> evaluation -> score.

`compute_score` is pure: given the AI's answers it always returns the same
result. The functions around it do the I/O.
"""

import logging
import uuid
from datetime import date, datetime, timezone

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models import Application, Candidate, Criterion, CriterionResult, Job, Score
from app.schemas.ai import CandidateProfile, Evaluation, ScoringProfile
from app.services import embeddings, experience, llm, scoring, storage
from app.services.extract_text import ExtractionError, extract_text
from app.services.quotes import normalize, quote_in_text
from app.services.redact import redact
from app.services.skill_match import prematch

log = logging.getLogger(__name__)

_WEIGHTED_ALIASES = {"pass": "meets", "fail": "not_shown", "unknown": "not_shown"}
_KNOCKOUT_ALIASES = {"meets": "pass", "partial": "unknown", "not_shown": "unknown"}


def compute_score(
    *,
    profile: ScoringProfile,
    criteria: list[dict],  # {"id", "text", "type", "importance"}
    candidate: dict,  # parsed candidate profile
    cv_text: str,  # the anonymised text the AI saw
    evaluation: Evaluation,
    hints: dict[str, dict],
    weights: dict | None,
    today: date,
) -> dict:
    """Turn the AI's rubric answers into scores. No quote, no credit."""
    norm = normalize(cv_text)
    dropped = 0

    def verified(quote: str | None) -> bool:
        return quote_in_text(quote, norm)

    # ---- skills -------------------------------------------------------
    ai_skills = {s.skill.strip().lower(): s for s in evaluation.skills}
    skill_rows: list[dict] = []
    for kind, skills in (("must", profile.must_have_skills), ("nice", profile.nice_to_have_skills)):
        for sk in skills:
            ai = ai_skills.get(sk.name.strip().lower())
            status, evidence = "not_shown", None
            if ai and ai.status != "not_shown":
                if verified(ai.evidence):
                    status, evidence = ai.status, ai.evidence.strip()
                else:
                    dropped += 1
            if status == "not_shown":
                # A literal match in the CV is verifiable on its own, but only proves the skill is listed.
                line = (hints.get(sk.name) or {}).get("exact_line")
                if line and verified(line):
                    status, evidence = "listed_only", line
            skill_rows.append({"skill": sk.name, "type": kind, "status": status, "evidence": evidence})

    must_statuses = [r["status"] for r in skill_rows if r["type"] == "must"]
    nice_statuses = [r["status"] for r in skill_rows if r["type"] == "nice"]

    # ---- experience: code calculates years from dates ------------------
    roles = candidate.get("work_history", [])
    total_years = experience.years_of_experience(roles, today)
    relevant_idx = [i for i in evaluation.relevant_role_indexes if 0 <= i < len(roles)]
    relevant_years = experience.years_of_experience(roles, today, relevant_idx)

    # ---- responsibilities ------------------------------------------------
    ai_resp = {r.index: r for r in evaluation.responsibilities}
    resp_rows = []
    for i, text in enumerate(profile.responsibilities):
        r = ai_resp.get(i)
        rating, evidence = 0, None
        if r and r.rating > 0:
            if verified(r.evidence):
                rating, evidence = r.rating, r.evidence.strip()
            else:
                dropped += 1
        resp_rows.append({"text": text, "rating": rating, "evidence": evidence})

    # ---- education and seniority ---------------------------------------
    edu_required = profile.education.required
    edu_match, edu_evidence = evaluation.education_match, evaluation.education_evidence
    if edu_match != "not_shown" and not verified(edu_evidence):
        if edu_required:
            dropped += 1
        edu_match, edu_evidence = "not_shown", None

    jd_parts = {
        "must_have": scoring.skills_score(must_statuses),
        "experience": scoring.experience_score(relevant_years, profile.min_years),
        "responsibilities": scoring.responsibilities_score([r["rating"] for r in resp_rows]),
        "nice_to_have": scoring.skills_score(nice_statuses),
        "education": scoring.education_score(edu_match, edu_required),
        "seniority": scoring.seniority_score(evaluation.seniority_match),
    }
    jd_match = scoring.jd_match_score(jd_parts)

    # ---- hiring criteria -------------------------------------------------
    ai_crit = {c.criterion_id: c for c in evaluation.criteria}
    crit_rows, weighted_results = [], []
    knockout_failed = needs_verify = False
    for c in criteria:
        ai = ai_crit.get(str(c["id"]))
        answer = ai.result if ai else None
        evidence = ai.evidence if ai else None
        if c["type"] == "knockout":
            result = _KNOCKOUT_ALIASES.get(answer, answer) or "unknown"
            if result in ("pass", "fail") and not verified(evidence):
                dropped += 1
                result = "unknown"  # never pass or fail a hard requirement without proof
            if result == "unknown":
                evidence, needs_verify = None, True
            knockout_failed = knockout_failed or result == "fail"
        else:
            result = _WEIGHTED_ALIASES.get(answer, answer) or "not_shown"
            if result != "not_shown" and not verified(evidence):
                dropped += 1
                result = "not_shown"
            if result == "not_shown":
                evidence = None
            weighted_results.append((int(c["importance"]), result))
        crit_rows.append(
            {
                "criterion_id": str(c["id"]),
                "text": c["text"],
                "type": c["type"],
                "importance": c["importance"],
                "result": result,
                "evidence": evidence.strip() if evidence else None,
            }
        )
    criteria_score = scoring.criteria_score(weighted_results)

    # ---- resume quality and overall -------------------------------------
    rubric = evaluation.quality.model_dump()
    quality = scoring.quality_score(rubric)
    w = scoring.weights_tuple(weights)
    uncapped = scoring.overall_score(jd_match, criteria_score, quality, w, knockout_failed=False)
    overall = scoring.overall_score(jd_match, criteria_score, quality, w, knockout_failed=knockout_failed)

    confidence = scoring.confidence(
        word_count=len(cv_text.split()),
        dated_roles=experience.dated_role_count(roles, today),
        skill_count=len(candidate.get("skills", [])),
        dropped_quotes=dropped,
    )

    def part(key: str, detail: str) -> dict:
        score = jd_parts[key]
        return {"score": None if score is None else round(score, 1), "weight": scoring.JD_WEIGHTS[key], "detail": detail}

    found = lambda rows: sum(1 for s in rows if s != "not_shown")  # noqa: E731
    breakdown = {
        "jd_components": {
            "must_have": part("must_have", f"{found(must_statuses)} of {len(must_statuses)} with evidence"),
            "experience": part("experience", f"{relevant_years:g} relevant of {profile.min_years:g} required years"),
            "responsibilities": part(
                "responsibilities",
                f"Rubric {sum(r['rating'] for r in resp_rows) / len(resp_rows):.1f} of 4" if resp_rows else "None listed",
            ),
            "nice_to_have": part("nice_to_have", f"{found(nice_statuses)} of {len(nice_statuses)}"),
            "education": part("education", edu_match.replace("_", " ") if edu_required else "Not required"),
            "seniority": part("seniority", evaluation.seniority_match.replace("_", " ")),
        },
        "quality_components": {
            k: {"score": scoring.rubric_score(rubric[k]), "weight": wt, "rating": rubric[k]}
            for k, wt in scoring.QUALITY_WEIGHTS.items()
        },
        "weights": {"jd": w[0], "criteria": w[1], "quality": w[2]},
        "uncapped_overall": uncapped,
        "matched_skills": [r["skill"] for r in skill_rows if r["status"] != "not_shown"],
        "missing_skills": [r["skill"] for r in skill_rows if r["status"] == "not_shown" and r["type"] == "must"],
        "total_years": total_years,
        "relevant_years": relevant_years,
        "required_years": profile.min_years,
        "knockouts": [r for r in crit_rows if r["type"] == "knockout"],
        "dropped_quotes": dropped,
        # Shown as information only; never deducted (they track life circumstances, not ability).
        "info_only": {
            "employment_gaps": experience.employment_gaps(roles, today),
            "roles_held": len(roles),
        },
    }
    evidence = {
        "skills": skill_rows,
        "criteria": crit_rows,
        "responsibilities": resp_rows,
        "responsibility_reason": evaluation.responsibility_reason,
        "education": {"match": edu_match, "evidence": edu_evidence},
        "summary": evaluation.summary,
        "red_flags": evaluation.red_flags,
        "interview_focus": evaluation.interview_focus,
    }
    return {
        "jd_match": round(jd_match, 2),
        "criteria_score": None if criteria_score is None else round(criteria_score, 2),
        "quality_score": round(quality, 2),
        "overall": overall,
        "band": scoring.band(overall),
        "confidence": confidence,
        "knockout_failed": knockout_failed,
        "needs_verify": needs_verify,
        "breakdown": breakdown,
        "evidence": evidence,
    }


# ------------------------------------------------------------------ prompts


def _numbered(items: list[str]) -> str:
    return "\n".join(f"{i}. {t}" for i, t in enumerate(items)) or "(none)"


def evaluation_variables(profile: ScoringProfile, criteria: list[dict], candidate: dict, cv_text: str, hints: dict) -> dict:
    def skills(items):
        return "\n".join(
            f"- {s.name}" + (f" (also: {', '.join(s.synonyms)})" if s.synonyms else "") for s in items
        ) or "(none)"

    edu = profile.education
    hint_lines = []
    for name, h in hints.items():
        if h.get("exact_line"):
            hint_lines.append(f'- {name}: literal match in line "{h["exact_line"][:160]}"')
        elif h.get("similar"):
            hint_lines.append(f"- {name}: similar phrases in CV: {', '.join(h['similar'])}")
    roles = candidate.get("work_history", [])
    return {
        "title": profile.title,
        "seniority": profile.seniority or "not stated",
        "min_years": f"{profile.min_years:g}",
        "must_have": skills(profile.must_have_skills),
        "nice_to_have": skills(profile.nice_to_have_skills),
        "responsibilities": _numbered(profile.responsibilities),
        "education": (
            f"{edu.level or 'any level'} in {', '.join(edu.fields) or 'any field'} "
            f"({'required' if edu.required else 'not required'})"
        ),
        "criteria": "\n".join(f"- id={c['id']} [{c['type'].upper()}] {c['text']}" for c in criteria) or "(none)",
        "work_history": "\n".join(
            f"{i}. {r.get('title') or '?'} ({r.get('start') or '?'} to {r.get('end') or '?'})" for i, r in enumerate(roles)
        )
        or "(none extracted)",
        "hints": "\n".join(hint_lines) or "(none)",
        "cv_text": cv_text[: llm.MAX_CV_CHARS],
        # Raw objects for the offline fake provider (not placeholders in the prompt).
        "_profile": profile.model_dump(),
        "_criteria": [{"id": str(c["id"]), "type": c["type"], "text": c["text"]} for c in criteria],
        "_candidate": candidate,
        "_cv_text": cv_text,
    }


def score_cv_text(
    profile: ScoringProfile,
    criteria: list[dict],
    cv_text: str,
    weights: dict | None = None,
    today: date | None = None,
) -> dict:
    """Score raw CV text in memory (no database). Used by the bias and gold-set harnesses."""
    extracted = llm.run("extract_cv", CandidateProfile, {"cv_text": cv_text[: llm.MAX_CV_CHARS]})
    prof: CandidateProfile = extracted.data
    candidate = prof.model_dump(exclude={"name", "email", "phone"})
    redacted = redact(cv_text, prof.name)
    phrases = list(candidate.get("skills", []))
    for p in candidate.get("projects", []):
        phrases.extend(p.get("skills", []))
    hints = prematch([s.model_dump() for s in profile.must_have_skills + profile.nice_to_have_skills], redacted, phrases)
    res = llm.run("evaluate", Evaluation, evaluation_variables(profile, criteria, candidate, redacted, hints))
    result = compute_score(
        profile=profile,
        criteria=criteria,
        candidate=candidate,
        cv_text=redacted,
        evaluation=res.data,
        hints=hints,
        weights=weights,
        today=today or datetime.now(timezone.utc).date(),
    )
    result["model_version"], result["prompt_version"] = res.model_version, res.prompt_version
    return result


# ---------------------------------------------------------------------- I/O


def _criteria_dicts(db: Session, job_id: uuid.UUID) -> list[dict]:
    rows = db.scalars(select(Criterion).where(Criterion.job_id == job_id).order_by(Criterion.created_at)).all()
    return [{"id": str(c.id), "text": c.text, "type": c.type, "importance": c.importance} for c in rows]


def save_score(db: Session, app: Application, result: dict, model_version: str, prompt_version: str) -> Score:
    db.execute(
        update(Score).where(Score.application_id == app.id, Score.is_current).values(is_current=False)
    )
    db.flush()
    overall = result["breakdown"]["uncapped_overall"] if app.knockout_override else result["overall"]
    score = Score(
        org_id=app.org_id,
        application_id=app.id,
        jd_match=result["jd_match"],
        criteria_score=result["criteria_score"],
        quality_score=result["quality_score"],
        overall=overall,
        band=scoring.band(overall),
        confidence=result["confidence"],
        knockout_failed=result["knockout_failed"],
        needs_verify=result["needs_verify"],
        breakdown=result["breakdown"],
        evidence=result["evidence"],
        model_version=model_version,
        prompt_version=prompt_version,
        is_current=True,
    )
    db.add(score)
    db.flush()
    for row in result["evidence"]["criteria"]:
        db.add(
            CriterionResult(
                org_id=app.org_id,
                score_id=score.id,
                criterion_id=uuid.UUID(row["criterion_id"]),
                result=row["result"],
                evidence_quote=row["evidence"],
            )
        )
    return score


def score_application(db: Session, app: Application) -> Score:
    """Run the evaluation call for an already-parsed CV and store a new score."""
    job, cand = app.job, app.candidate
    if not job.scoring_profile:
        raise llm.LLMError("This job has no scoring profile yet. Review the job requirements first.")
    profile = ScoringProfile.model_validate(job.scoring_profile)
    criteria = _criteria_dicts(db, job.id)
    candidate = cand.parsed_profile or {}
    cv_text = cand.redacted_text or ""

    phrases = list(candidate.get("skills", []))
    for p in candidate.get("projects", []):
        phrases.extend(p.get("skills", []))
    all_skills = [s.model_dump() for s in profile.must_have_skills + profile.nice_to_have_skills]
    hints = prematch(all_skills, cv_text, phrases)

    res = llm.run("evaluate", Evaluation, evaluation_variables(profile, criteria, candidate, cv_text, hints))
    result = compute_score(
        profile=profile,
        criteria=criteria,
        candidate=candidate,
        cv_text=cv_text,
        evaluation=res.data,
        hints=hints,
        weights=job.weights,
        today=datetime.now(timezone.utc).date(),
    )
    score = save_score(db, app, result, res.model_version, res.prompt_version)
    app.status, app.error = "scored", None
    return score


def parse_candidate(db: Session, cand: Candidate) -> None:
    """Text extraction, profile extraction and redaction. Each step is cached on the candidate."""
    if not cand.cv_text:
        cand.cv_text = extract_text(storage.get(cand.cv_file_url), cand.cv_filename)
    if cand.parsed_profile is None:
        res = llm.run("extract_cv", CandidateProfile, {"cv_text": cand.cv_text[: llm.MAX_CV_CHARS]})
        prof: CandidateProfile = res.data
        extracted_name = prof.name
        cand.name = cand.name or prof.name
        cand.email = cand.email or prof.email
        cand.phone = cand.phone or prof.phone
        # Contact details live on the candidate row; the stored profile is what scoring sees.
        cand.parsed_profile = prof.model_dump(exclude={"name", "email", "phone"})
        cand.profile_model_version = res.model_version
        cand.profile_prompt_version = res.prompt_version
        text = redact(cand.cv_text, cand.name)
        if extracted_name and extracted_name != cand.name:
            text = redact(text, extracted_name)
        cand.redacted_text = text
    if cand.redacted_text is None:
        cand.redacted_text = redact(cand.cv_text, cand.name)
    if cand.embedding is None:
        try:
            summary = " ".join(cand.parsed_profile.get("skills", []))[:2000] or cand.redacted_text[:2000]
            cand.embedding = embeddings.embed([summary])[0]
        except Exception as e:  # embeddings are optional
            log.warning("Embedding failed for candidate %s: %s", cand.id, e)


def process_application(db: Session, app_id: uuid.UUID) -> None:
    """Full pipeline for one application. Failures are recorded on the row, never raised."""
    app = db.get(Application, app_id)
    if app is None:
        return
    app.status, app.error = "processing", None
    db.commit()
    try:
        parse_candidate(db, app.candidate)
        db.commit()
        score_application(db, app)
        db.commit()
    except (ExtractionError, llm.LLMError) as e:
        db.rollback()
        app = db.get(Application, app_id)
        app.status, app.error = "failed", str(e)
        db.commit()
    except Exception as e:
        log.exception("Processing failed for application %s", app_id)
        db.rollback()
        app = db.get(Application, app_id)
        app.status, app.error = "failed", f"Unexpected error while processing this CV ({type(e).__name__})."
        db.commit()


def rescore_application(db: Session, app_id: uuid.UUID) -> None:
    """Re-run only the evaluation call; the stored candidate profile is reused."""
    app = db.get(Application, app_id)
    if app is None or app.candidate.parsed_profile is None:
        return
    try:
        score_application(db, app)
        db.commit()
    except Exception as e:
        log.exception("Re-score failed for application %s", app_id)
        db.rollback()
        app = db.get(Application, app_id)
        app.status, app.error = "failed", str(e) if isinstance(e, llm.LLMError) else "Re-scoring failed."
        db.commit()


def reweight_job(db: Session, job: Job) -> int:
    """Overall weights changed: recompute overall scores from stored parts, no AI call."""
    w = scoring.weights_tuple(job.weights)
    rows = db.execute(
        select(Score, Application)
        .join(Application, Application.id == Score.application_id)
        .where(Application.job_id == job.id, Score.is_current)
    ).all()
    for score, app in rows:
        uncapped = scoring.overall_score(score.jd_match, score.criteria_score, score.quality_score, w)
        capped = scoring.overall_score(score.jd_match, score.criteria_score, score.quality_score, w, score.knockout_failed)
        overall = uncapped if app.knockout_override else capped
        score.overall, score.band = overall, scoring.band(overall)
        score.breakdown = {**score.breakdown, "uncapped_overall": uncapped, "weights": {"jd": w[0], "criteria": w[1], "quality": w[2]}}
    return len(rows)
