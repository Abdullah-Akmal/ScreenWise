"""Unit tests for every scoring formula, including the blueprint's worked example."""

from datetime import date

import pytest

from app.schemas.ai import Evaluation, ScoringProfile
from app.services import scoring
from app.services.pipeline import compute_score

TODAY = date(2026, 11, 16)


def test_skill_credit():
    assert scoring.skills_score(["used_in_work"] * 5 + ["not_shown"]) == pytest.approx(83.33, abs=0.01)
    assert scoring.skills_score(["listed_only"]) == 60
    assert scoring.skills_score(["used_in_work", "listed_only", "not_shown"]) == pytest.approx(53.33, abs=0.01)
    assert scoring.skills_score([]) is None


def test_experience_score():
    assert scoring.experience_score(4, 5) == 80
    assert scoring.experience_score(5, 5) == 100
    assert scoring.experience_score(9, 5) == 100
    assert scoring.experience_score(0, 5) == 0
    assert scoring.experience_score(2, 0) == 100


def test_rubric_education_seniority():
    assert scoring.rubric_score(3.4) == pytest.approx(85)
    assert scoring.responsibilities_score([4, 4, 3, 3, 3]) == pytest.approx(85)
    assert scoring.education_score("meets", True) == 100
    assert scoring.education_score("related", True) == 70
    assert scoring.education_score("not_shown", True) == 0
    assert scoring.education_score("not_shown", False) == 100
    assert [scoring.seniority_score(m) for m in ("match", "one_level_off", "further")] == [100, 60, 20]


def test_criteria_score():
    assert scoring.criteria_score([(3, "meets"), (1, "not_shown")]) == 75
    assert scoring.criteria_score([(5, "partial"), (5, "meets")]) == 75
    assert scoring.criteria_score([]) is None


def test_quality_score():
    rubric = {"quantified": 3, "progression": 2, "clarity": 3, "relevance": 3, "completeness": 3}
    assert scoring.quality_score(rubric) == pytest.approx(70)
    assert scoring.quality_score(dict.fromkeys(rubric, 4)) == 100


def test_overall_and_knockout_cap():
    assert scoring.overall_score(82, 75, 70) == 78
    assert scoring.overall_score(82, 75, 70, knockout_failed=True) == 40
    assert scoring.overall_score(30, 20, 40, knockout_failed=True) == 28  # the cap never raises a score
    assert scoring.overall_score(80, 60, 70, w=(0.3, 0.6, 0.1)) == 67
    # no weighted criteria: the other two weights renormalise
    assert scoring.overall_score(80, None, 60) == scoring.round_half_up((0.5 * 80 + 0.15 * 60) / 0.65)


def test_rounding_and_bands():
    assert scoring.round_half_up(77.5) == 78
    assert scoring.round_half_up(78.5) == 79  # not banker's rounding
    assert [scoring.band(x) for x in (100, 85, 84, 70, 69, 55, 54, 0)] == [
        "Strong match", "Strong match", "Good match", "Good match", "Possible", "Possible", "Weak match", "Weak match",
    ]


def test_confidence():
    assert scoring.confidence(word_count=20, dated_roles=0, skill_count=1) == "Low"
    assert scoring.confidence(word_count=500, dated_roles=2, skill_count=8) == "High"
    assert scoring.confidence(word_count=200, dated_roles=1, skill_count=2) == "Medium"
    assert scoring.confidence(word_count=500, dated_roles=2, skill_count=8, dropped_quotes=3) == "Medium"


# ------------------------------------------------------------ worked example

API_LINE = "Built payment APIs in Python and Django serving 2M requests/day"
CV_TEXT = f"""Senior Developer at Acme Tech, 2022-11 to present
{API_LINE}
Tuned PostgreSQL queries and designed REST APIs for partners
Containerised services with Docker and deployed with Kubernetes
Used Redis for caching
Mentored 2 interns
BS Computer Science, 2019
"""
WEIGHTED = [
    {"id": "c1", "text": "Has built payment systems", "type": "weighted", "importance": 3},
    {"id": "c2", "text": "Has led a team of 3 or more", "type": "weighted", "importance": 1},
]
WEIGHTED_ANSWERS = [
    {"criterion_id": "c1", "result": "meets", "evidence": API_LINE},
    {"criterion_id": "c2", "result": "not_shown", "evidence": None},
]


def worked_example(evaluation: dict | None = None, **overrides):
    profile = ScoringProfile.model_validate(
        {
            "title": "Senior Python Developer",
            "seniority": "senior",
            "must_have_skills": [{"name": n} for n in ["Python", "Django", "PostgreSQL", "REST APIs", "Docker", "AWS"]],
            "nice_to_have_skills": [{"name": n} for n in ["Kubernetes", "Redis", "GraphQL", "Terraform"]],
            "min_years": 5,
            "education": {"level": "bachelor", "fields": ["Computer Science"], "required": True},
            "responsibilities": ["r0", "r1", "r2", "r3", "r4"],
        }
    )
    answers = {
        "skills": [
            {"skill": "Python", "status": "used_in_work", "evidence": API_LINE},
            {"skill": "Django", "status": "used_in_work", "evidence": API_LINE},
            {"skill": "PostgreSQL", "status": "used_in_work", "evidence": "Tuned PostgreSQL queries"},
            {"skill": "REST APIs", "status": "used_in_work", "evidence": "designed REST APIs for partners"},
            {"skill": "Docker", "status": "used_in_work", "evidence": "Containerised services with Docker"},
            {"skill": "AWS", "status": "not_shown", "evidence": None},
            {"skill": "Kubernetes", "status": "used_in_work", "evidence": "deployed with Kubernetes"},
            {"skill": "Redis", "status": "used_in_work", "evidence": "Used Redis for caching"},
            {"skill": "GraphQL", "status": "not_shown", "evidence": None},
            {"skill": "Terraform", "status": "not_shown", "evidence": None},
        ],
        "criteria": WEIGHTED_ANSWERS,
        # ratings average 3.4 of 4
        "responsibilities": [{"index": i, "rating": r, "evidence": API_LINE} for i, r in enumerate([4, 4, 3, 3, 3])],
        "relevant_role_indexes": [0],
        "education_match": "meets",
        "education_evidence": "BS Computer Science, 2019",
        "seniority_match": "match",
        "quality": {"quantified": 3, "progression": 2, "clarity": 3, "relevance": 3, "completeness": 3},
        "summary": "Strong Django and PostgreSQL backend work; 1 year short of required experience; no AWS shown.",
    }
    answers.update(evaluation or {})
    args = dict(
        profile=profile,
        criteria=WEIGHTED,
        candidate={
            "work_history": [{"title": "Senior Developer", "company": "Acme Tech", "start": "2022-11", "end": "present", "bullets": []}],
            "skills": ["Python", "Django", "PostgreSQL", "Docker"],
        },
        cv_text=CV_TEXT,
        evaluation=Evaluation.model_validate(answers),
        hints={},
        weights=None,
        today=TODAY,
    )
    args.update(overrides)
    return compute_score(**args)


def test_worked_example_reproduces_exactly():
    """Blueprint page 6: JD Match 82, Criteria 75, Quality 70, Overall 78, Good match."""
    r = worked_example()
    parts = r["breakdown"]["jd_components"]
    assert parts["must_have"]["score"] == 83.3  # 5 of 6 with evidence
    assert parts["experience"]["score"] == 80.0  # 4 of 5 years
    assert parts["responsibilities"]["score"] == 85.0  # rubric 3.4 of 4
    assert parts["nice_to_have"]["score"] == 50.0  # 2 of 4
    assert parts["education"]["score"] == 100.0
    assert parts["seniority"]["score"] == 100.0
    assert round(r["jd_match"]) == 82
    assert r["criteria_score"] == 75
    assert r["quality_score"] == 70
    assert r["overall"] == 78
    assert r["band"] == "Good match"
    assert r["breakdown"]["missing_skills"] == ["AWS"]
    assert r["breakdown"]["relevant_years"] == 4.0


def test_made_up_quote_gets_no_credit():
    """An evidence quote that is not in the CV is dropped, and its credit with it."""
    honest = worked_example()
    lying_skills = [
        {"skill": "Python", "status": "used_in_work", "evidence": API_LINE},
        {"skill": "Django", "status": "used_in_work", "evidence": API_LINE},
        {"skill": "PostgreSQL", "status": "used_in_work", "evidence": "Tuned PostgreSQL queries"},
        {"skill": "REST APIs", "status": "used_in_work", "evidence": "designed REST APIs for partners"},
        {"skill": "Docker", "status": "used_in_work", "evidence": "Containerised services with Docker"},
        # the CV never mentions AWS: this quote is invented
        {"skill": "AWS", "status": "used_in_work", "evidence": "Deployed microservices on AWS ECS and Lambda"},
        {"skill": "Kubernetes", "status": "used_in_work", "evidence": "deployed with Kubernetes"},
        {"skill": "Redis", "status": "used_in_work", "evidence": "Used Redis for caching"},
    ]
    lying = worked_example(evaluation={"skills": lying_skills})
    aws = next(s for s in lying["evidence"]["skills"] if s["skill"] == "AWS")
    assert aws["status"] == "not_shown" and aws["evidence"] is None
    assert lying["breakdown"]["dropped_quotes"] == 1
    assert lying["jd_match"] == honest["jd_match"]  # the invented quote bought nothing
    assert lying["overall"] == honest["overall"]


def test_literal_match_without_ai_quote_counts_as_listed_only():
    r = worked_example(evaluation={"skills": []}, hints={"Python": {"exact_line": API_LINE, "similar": []}})
    python = next(s for s in r["evidence"]["skills"] if s["skill"] == "Python")
    assert python["status"] == "listed_only"


def knockout(result, evidence):
    return worked_example(
        criteria=[*WEIGHTED, {"id": "k1", "text": "Bachelor's degree", "type": "knockout", "importance": 3}],
        evaluation={"criteria": [*WEIGHTED_ANSWERS, {"criterion_id": "k1", "result": result, "evidence": evidence}]},
    )


def test_knockout_fail_caps_overall_at_40():
    r = knockout("fail", "BS Computer Science, 2019")
    assert r["knockout_failed"] is True
    assert r["overall"] == 40
    assert r["breakdown"]["uncapped_overall"] == 78
    assert r["band"] == "Weak match"


def test_knockout_pass_does_not_change_score():
    r = knockout("pass", "BS Computer Science, 2019")
    assert r["knockout_failed"] is False and r["needs_verify"] is False
    assert r["overall"] == 78 and r["criteria_score"] == 75  # knockouts are not part of the weighted score


@pytest.mark.parametrize(
    "answer,quote",
    [("fail", None), ("fail", "Dropped out of university"), ("unknown", None), ("pass", "made up")],
)
def test_knockout_without_proof_is_verify_not_fail(answer, quote):
    r = knockout(answer, quote)
    assert r["knockout_failed"] is False
    assert r["needs_verify"] is True
    assert r["overall"] == 78


def test_same_answers_same_score():
    assert worked_example() == worked_example()
