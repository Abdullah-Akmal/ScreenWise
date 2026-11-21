"""End-to-end API tests: tenancy, the CV pipeline, review decisions and safeguards."""

import io
import zipfile

from tests import samples
from tests.conftest import make_client


def create_job(client, criteria=()):
    job = client.post("/jobs", json={"jd_text": samples.JD}).json()
    r = client.post(f"/jobs/{job['id']}/parse-jd")
    assert r.status_code == 200, r.text
    for c in criteria:
        assert client.post(f"/jobs/{job['id']}/criteria", json=c).status_code == 200
    return r.json()


def upload(client, job_id, files):
    payload = [("files", (name, data, "application/octet-stream")) for name, data in files]
    r = client.post(f"/jobs/{job_id}/cvs", files=payload)
    assert r.status_code == 200, r.text
    return r.json()


def ranked(client, job_id, **params):
    return client.get(f"/jobs/{job_id}/applications", params=params).json()


def scored_job(client, criteria=()):
    job = create_job(client, criteria)
    upload(client, job["id"], [("strong.docx", samples.docx_bytes(samples.STRONG_CV)), ("weak.pdf", samples.pdf_bytes(samples.WEAK_CV))])
    return job


# ---------------------------------------------------------------- tenancy


def test_two_companies_only_see_their_own_data():
    a, b = make_client("Company A"), make_client("Company B")
    job_a = scored_job(a)
    create_job(b)
    assert [j["id"] for j in a.get("/jobs").json()] == [job_a["id"]]
    assert job_a["id"] not in [j["id"] for j in b.get("/jobs").json()]

    app_id = ranked(a, job_a["id"])["items"][0]["id"]
    # every route that takes an id refuses another company's rows
    assert b.get(f"/jobs/{job_a['id']}").status_code == 404
    assert b.get(f"/jobs/{job_a['id']}/applications").status_code == 404
    assert b.get(f"/applications/{app_id}").status_code == 404
    assert b.get(f"/applications/{app_id}/cv").status_code == 404
    assert b.patch(f"/applications/{app_id}", json={"stage": "rejected"}).status_code == 404
    assert b.post(f"/jobs/{job_a['id']}/cvs", files=[("files", ("x.docx", b"x", "a/b"))]).status_code == 404
    assert b.post("/applications/bulk", json={"ids": [app_id], "action": "reject", "confirm": True}).json() == {"updated": 0}
    assert a.get(f"/applications/{app_id}").json()["stage"] == "applied"


def test_requires_login_and_roles(client):
    from fastapi.testclient import TestClient

    from app.main import app

    assert TestClient(app).get("/jobs").status_code == 401
    member = {"name": "Ivy", "email": f"ivy-{client.email}", "role": "interviewer", "password": "password123"}
    assert client.post("/team", json=member).status_code == 200
    interviewer = TestClient(app)
    assert interviewer.post("/auth/login", json={"email": member["email"], "password": "password123"}).status_code == 200
    assert interviewer.get("/jobs").status_code == 200  # read-only access
    assert interviewer.post("/jobs", json={"jd_text": samples.JD}).status_code == 403
    assert interviewer.put("/settings", json={"anonymised_mode": True}).status_code == 403
    assert interviewer.post("/auth/login", json={"email": member["email"], "password": "wrong-password"}).status_code == 401


# ---------------------------------------------------------------- pipeline


def test_jd_parsing_builds_a_scoring_profile(client):
    profile = create_job(client)["scoring_profile"]
    must = [s["name"] for s in profile["must_have_skills"]]
    assert {"Python", "Django", "PostgreSQL", "Docker", "AWS"} <= set(must)
    assert [s["name"] for s in profile["nice_to_have_skills"]] == ["Kubernetes", "Redis"]
    assert profile["min_years"] == 5 and profile["seniority"] == "senior"
    assert len(profile["responsibilities"]) == 3


def test_mixed_batch_every_file_scored_or_clearly_failed(client):
    job = create_job(client)
    zipped = io.BytesIO()
    with zipfile.ZipFile(zipped, "w") as zf:
        zf.writestr("inside.pdf", samples.pdf_bytes(samples.WEAK_CV))
    result = upload(
        client,
        job["id"],
        [
            ("strong.docx", samples.docx_bytes(samples.STRONG_CV)),
            ("batch.zip", zipped.getvalue()),
            ("locked.pdf", samples.pdf_bytes(samples.STRONG_CV, password="pw")),
            ("broken.pdf", b"%PDF-1.4 not a pdf"),
            ("notes.txt", b"hello"),
            ("again.docx", samples.docx_bytes(samples.STRONG_CV)),  # same bytes as strong.docx
        ],
    )
    outcomes = {r["filename"]: r["outcome"] for r in result["results"]}
    assert outcomes == {
        "strong.docx": "queued", "inside.pdf": "queued", "locked.pdf": "queued", "broken.pdf": "queued",
        "notes.txt": "rejected", "again.docx": "duplicate",
    }

    status = client.get("/processing/status", params={"job_id": job["id"]}).json()
    assert (status["total"], status["scored"], status["failed"], status["in_progress"]) == (4, 2, 2, False)

    failed = ranked(client, job["id"], tab="unprocessed")["items"]
    reasons = sorted(f["error"] for f in failed)
    assert "corrupt" in reasons[0] and "password-protected" in reasons[1]

    rows = ranked(client, job["id"])["items"]
    assert [r["candidate"]["name"] for r in rows] == ["Ayesha Khan", "Bilal Ahmed"]  # sorted by overall
    assert rows[0]["score"]["overall"] > rows[1]["score"]["overall"]


def test_candidate_detail_has_evidence_for_every_credit(client):
    job = scored_job(client)
    app_id = ranked(client, job["id"])["items"][0]["id"]
    d = client.get(f"/applications/{app_id}").json()
    detail = d["score_detail"]
    cv = d["cv"]["text"].lower()
    credited = [s for s in detail["evidence"]["skills"] if s["status"] != "not_shown"]
    assert len(credited) >= 4
    for s in credited:
        assert " ".join(s["evidence"].lower().split()) in " ".join(cv.split())  # quoted word for word
    assert detail["breakdown"]["missing_skills"] == ["AWS"]
    assert detail["model_version"] == "fake-heuristic-v1" and detail["prompt_version"] == "evaluate_v1"
    # years come from dates, in code: Jan 2018 to now with no gap
    assert detail["breakdown"]["total_years"] >= 8
    assert d["profile"]["work_history"][0]["start"] == "2021-03"
    assert "name" not in d["profile"]  # the stored profile carries no contact details
    assert client.get(f"/applications/{app_id}/cv").status_code == 200


def test_knockout_moves_candidate_to_separate_tab_and_can_be_overridden(client):
    job = scored_job(client, [{"text": "Bachelor's degree", "type": "knockout"}])
    main = ranked(client, job["id"])
    out = ranked(client, job["id"], tab="knockout")
    assert [r["candidate"]["name"] for r in main["items"]] == ["Ayesha Khan"]
    assert [r["candidate"]["name"] for r in out["items"]] == ["Bilal Ahmed"]
    weak = out["items"][0]
    assert weak["score"]["knockout_failed"] and weak["score"]["overall"] <= 40
    assert weak["stage"] == "applied"  # flagged, never silently rejected

    r = client.patch(f"/applications/{weak['id']}", json={"knockout_override": True}).json()
    assert r["knockout_override"] is True
    assert len(ranked(client, job["id"])["items"]) == 2
    assert ranked(client, job["id"], tab="knockout")["items"] == []


def test_filters_and_compare(client):
    job = scored_job(client)
    rows = ranked(client, job["id"])["items"]
    top = rows[0]["score"]["overall"]
    assert len(ranked(client, job["id"], min_score=top)["items"]) == 1
    assert len(ranked(client, job["id"], missing_skill="Python")["items"]) == 1  # only the weak CV lacks Python
    assert [r["candidate"]["name"] for r in ranked(client, job["id"], q="ayesha")["items"]] == ["Ayesha Khan"]
    assert len(ranked(client, job["id"], stage="shortlisted")["items"]) == 0

    ids = ",".join(r["id"] for r in rows)
    cmp = client.get(f"/jobs/{job['id']}/compare", params={"ids": ids}).json()
    assert len(cmp["candidates"]) == 2 and cmp["candidates"][0]["score_detail"]
    assert client.get(f"/jobs/{job['id']}/compare", params={"ids": rows[0]["id"]}).status_code == 422


# -------------------------------------------------------------- decisions


def test_bulk_reject_needs_explicit_confirmation(client):
    job = scored_job(client)
    ids = [r["id"] for r in ranked(client, job["id"])["items"]]
    assert client.post("/applications/bulk", json={"ids": ids, "action": "reject"}).status_code == 409
    assert all(r["stage"] == "applied" for r in ranked(client, job["id"])["items"])
    assert client.post("/applications/bulk", json={"ids": ids, "action": "reject", "confirm": True}).json() == {"updated": 2}
    assert all(r["stage"] == "rejected" for r in ranked(client, job["id"])["items"])
    assert client.post("/applications/bulk", json={"ids": ids[:1], "action": "shortlist"}).json() == {"updated": 1}


def test_every_decision_is_audited(client):
    job = scored_job(client)
    app_id = ranked(client, job["id"])["items"][0]["id"]
    client.patch(f"/applications/{app_id}", json={"stage": "shortlisted"})
    actions = [a["action"] for a in client.get("/audit").json()]
    for expected in ("org.signup", "job.create", "cv.upload", "application.shortlisted"):
        assert expected in actions
    entry = next(a for a in client.get("/audit").json() if a["action"] == "application.shortlisted")
    assert entry["user"] == "Admin" and entry["detail"] == {"from": "applied", "to": "shortlisted"}


def test_protected_attribute_criteria_are_blocked(client):
    job = create_job(client)
    r = client.post(f"/jobs/{job['id']}/criteria", json={"text": "Must be under 30 years old", "type": "knockout"})
    assert r.status_code == 422 and "age" in r.json()["detail"]
    assert client.post(f"/jobs/{job['id']}/criteria", json={"text": "Male candidates preferred"}).status_code == 422
    assert client.get(f"/jobs/{job['id']}/criteria").json() == []
    assert client.post(f"/jobs/{job['id']}/criteria", json={"text": "Has led a team of 3 or more", "importance": 5}).status_code == 200


def test_anonymised_mode_hides_identity_until_shortlisted(client):
    job = scored_job(client)
    assert client.put("/settings", json={"anonymised_mode": True}).status_code == 200
    row = ranked(client, job["id"])["items"][0]
    assert row["candidate"]["name"] is None and row["candidate"]["email"] is None and row["candidate"]["anonymised"]
    assert row["candidate"]["label"].startswith("Candidate ")
    d = client.get(f"/applications/{row['id']}").json()
    assert "Ayesha" not in d["cv"]["text"] and "example.com" not in d["cv"]["text"] and d["cv"]["has_file"] is False
    assert client.get(f"/applications/{row['id']}/cv").status_code == 403
    assert ranked(client, job["id"], q="ayesha")["items"] == []  # search cannot leak names

    shortlisted = client.patch(f"/applications/{row['id']}", json={"stage": "shortlisted"}).json()
    assert shortlisted["candidate"]["name"] == "Ayesha Khan"


# --------------------------------------------------------------- re-score


def test_weights_change_recomputes_without_ai_and_profile_change_rescores(client):
    job = scored_job(client, [{"text": "Mentor junior developers and review code", "importance": 5}])
    before = ranked(client, job["id"])["items"][0]
    profile = client.get(f"/jobs/{job['id']}").json()["scoring_profile"]

    r = client.put(f"/jobs/{job['id']}/profile", json={"scoring_profile": profile, "weights": {"jd": 0.2, "criteria": 0.7, "quality": 0.1}}).json()
    assert r["rescoring"] is False and r["reweighted"] == 2
    after = ranked(client, job["id"])["items"][0]
    assert after["score"]["jd_match"] == before["score"]["jd_match"]
    assert after["score"]["overall"] != before["score"]["overall"]
    assert client.get(f"/applications/{before['id']}").json()["score_runs"] == 1  # no new scoring run

    # moving AWS out of the must-haves is a profile change: every CV is re-evaluated
    profile["must_have_skills"] = [s for s in profile["must_have_skills"] if s["name"] != "AWS"]
    r = client.put(f"/jobs/{job['id']}/profile", json={"scoring_profile": profile}).json()
    assert r["rescoring"] is True
    d = client.get(f"/applications/{before['id']}").json()
    assert d["score_runs"] == 2  # old run kept for audit
    assert d["score_detail"]["breakdown"]["missing_skills"] == []
    assert d["score"]["jd_match"] > after["score"]["jd_match"]


def test_criteria_change_flags_job_for_rescore(client):
    job = scored_job(client)
    client.post(f"/jobs/{job['id']}/criteria", json={"text": "Fintech or banking experience"})
    assert client.get(f"/jobs/{job['id']}").json()["rescore_needed"] is True
    assert client.post(f"/jobs/{job['id']}/rescore").status_code == 200
    j = client.get(f"/jobs/{job['id']}").json()
    assert j["rescore_needed"] is False
    row = ranked(client, job["id"])["items"][0]
    assert row["score"]["criteria_score"] is not None


# ----------------------------------------------------------- public apply


def test_public_apply_form_needs_consent_and_queues_cv(client):
    from fastapi.testclient import TestClient

    from app.main import app

    job = create_job(client)
    public = TestClient(app)
    slug = job["apply_slug"]
    assert public.get(f"/apply/{slug}").json()["title"] == "Senior Python Developer"
    form = {"name": "Ayesha Khan", "email": "ayesha@example.com", "consent": "false"}
    cv = {"cv": ("cv.docx", samples.docx_bytes(samples.STRONG_CV), "application/octet-stream")}
    assert public.post(f"/apply/{slug}", data=form, files=cv).status_code == 422
    assert public.post(f"/apply/{slug}", data={**form, "consent": "true", "email": "nope"}, files=cv).status_code == 422
    assert public.post(f"/apply/{slug}", data={**form, "consent": "true"}, files=cv).status_code == 200
    row = ranked(client, job["id"])["items"][0]
    assert row["source"] == "apply_link" and row["candidate"]["email"] == "ayesha@example.com"

    client.patch(f"/jobs/{job['id']}", json={"status": "closed"})
    assert public.get(f"/apply/{slug}").status_code == 404


# ------------------------------------------------- retention and deletion


def test_deletion_request_removes_candidate_and_file(client, db):
    from app.models import Candidate
    from app.services import storage

    job = scored_job(client)
    row = ranked(client, job["id"])["items"][0]
    cand = db.query(Candidate).filter(Candidate.name == row["candidate"]["name"]).order_by(Candidate.created_at.desc()).first()
    key = cand.cv_file_url
    assert storage.get(key)
    assert client.delete(f"/candidates/{row['id']}").status_code == 200
    assert client.get(f"/applications/{row['id']}").status_code == 404
    assert len(ranked(client, job["id"])["items"]) == 1
    try:
        storage.get(key)
        raise AssertionError("CV file should be gone")
    except FileNotFoundError:
        pass


def test_retention_job_deletes_only_expired_candidates(client, db):
    from datetime import timedelta

    from app.models import Candidate, now_utc
    from app.workers import tasks

    job = scored_job(client)
    client.put("/settings", json={"retention_months": 6})
    rows = ranked(client, job["id"])["items"]
    old = db.query(Candidate).filter(Candidate.email == "bilal@example.com").order_by(Candidate.created_at.desc()).first()
    old.created_at = now_utc() - timedelta(days=200)
    db.commit()
    assert tasks.retention_cleanup() >= 1
    left = ranked(client, job["id"])["items"]
    assert len(rows) == 2 and [r["candidate"]["name"] for r in left] == ["Ayesha Khan"]
