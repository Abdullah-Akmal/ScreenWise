"""Every score formula, as pure functions.

Design rule: the AI judges, the code calculates. The model only answers small
rubric questions with quoted evidence; nothing in here calls a model, so the
same answers always produce the same score.
"""

import math

JD_WEIGHTS = {
    "must_have": 35,
    "experience": 25,
    "responsibilities": 15,
    "nice_to_have": 10,
    "education": 10,
    "seniority": 5,
}
QUALITY_WEIGHTS = {
    "quantified": 30,
    "progression": 20,
    "clarity": 20,
    "relevance": 15,
    "completeness": 15,
}
DEFAULT_OVERALL_WEIGHTS = {"jd": 0.50, "criteria": 0.35, "quality": 0.15}

SKILL_CREDIT = {"used_in_work": 1.0, "listed_only": 0.6, "not_shown": 0.0}
CRITERION_CREDIT = {"meets": 1.0, "partial": 0.5, "not_shown": 0.0}
EDUCATION_SCORE = {"meets": 100.0, "related": 70.0, "not_shown": 0.0}
SENIORITY_SCORE = {"match": 100.0, "one_level_off": 60.0, "further": 20.0}

KNOCKOUT_CAP = 40
BANDS = [(85, "Strong match"), (70, "Good match"), (55, "Possible"), (0, "Weak match")]


def round_half_up(x: float) -> int:
    """Python's round() is banker's rounding; scores should round .5 up."""
    return int(math.floor(x + 0.5))


def skills_score(statuses: list[str]) -> float | None:
    """Share of skills found. Used in a job or project = 1.0, listed only = 0.6, missing = 0.

    Returns None when the profile lists no skills, so the component is left out.
    """
    if not statuses:
        return None
    return 100.0 * sum(SKILL_CREDIT[s] for s in statuses) / len(statuses)


def experience_score(relevant_years: float, required_years: float) -> float:
    if required_years <= 0 or relevant_years >= required_years:
        return 100.0
    return 100.0 * max(relevant_years, 0.0) / required_years


def rubric_score(rating: float, scale: float = 4.0) -> float:
    """Convert a 0-4 rubric rating to 0-100."""
    return 100.0 * min(max(rating, 0.0), scale) / scale


def responsibilities_score(ratings: list[int]) -> float | None:
    """Each JD responsibility is rated 0-4 by the AI; the code averages them."""
    if not ratings:
        return None
    return rubric_score(sum(ratings) / len(ratings))


def education_score(match: str, required: bool) -> float:
    """Meets = 100, related field = 70, not shown = 0 (or 100 if the JD requires none)."""
    if not required:
        return 100.0
    return EDUCATION_SCORE[match]


def seniority_score(match: str) -> float:
    return SENIORITY_SCORE[match]


def weighted(parts: dict[str, float | None], weights: dict[str, float]) -> float:
    """Weighted average over the parts that exist; weights renormalise over them."""
    present = {k: v for k, v in parts.items() if v is not None and weights.get(k, 0) > 0}
    total = sum(weights[k] for k in present)
    if total <= 0:
        return 0.0
    return sum(present[k] * weights[k] for k in present) / total


def jd_match_score(parts: dict[str, float | None]) -> float:
    return weighted(parts, JD_WEIGHTS)


def criteria_score(results: list[tuple[int, str]]) -> float | None:
    """sum(importance x result) / sum(importance) x 100 over weighted criteria.

    `results` is a list of (importance 1-5, "meets" | "partial" | "not_shown").
    Returns None when the job has no weighted criteria.
    """
    total = sum(imp for imp, _ in results)
    if total <= 0:
        return None
    return 100.0 * sum(imp * CRITERION_CREDIT[r] for imp, r in results) / total


def quality_score(rubric: dict[str, int]) -> float:
    return weighted({k: rubric_score(rubric[k]) for k in QUALITY_WEIGHTS}, QUALITY_WEIGHTS)


def overall_score(
    jd: float,
    criteria: float | None,
    quality: float,
    w: tuple[float, float, float] = (0.50, 0.35, 0.15),
    knockout_failed: bool = False,
) -> int:
    """Overall = w_jd x JD Match + w_criteria x Criteria + w_quality x Resume Quality.

    A failed knockout caps the result at 40. If the job has no weighted criteria
    the remaining two weights are renormalised.
    """
    score = weighted(
        {"jd": jd, "criteria": criteria, "quality": quality},
        {"jd": w[0], "criteria": w[1], "quality": w[2]},
    )
    if knockout_failed:
        score = min(score, KNOCKOUT_CAP)
    return round_half_up(score)


def band(overall: float) -> str:
    for floor, name in BANDS:
        if overall >= floor:
            return name
    return BANDS[-1][1]


def confidence(word_count: int, dated_roles: int, skill_count: int, dropped_quotes: int = 0) -> str:
    """How much usable information the CV had. Low tells the recruiter to look manually."""
    if word_count < 150 or (dated_roles == 0 and skill_count == 0):
        level = 0
    elif word_count >= 300 and dated_roles >= 1 and skill_count >= 3:
        level = 2
    else:
        level = 1
    if dropped_quotes >= 3 and level > 0:
        level -= 1  # the model's evidence was unreliable on this CV
    return ["Low", "Medium", "High"][level]


def weights_tuple(weights: dict | None) -> tuple[float, float, float]:
    w = {**DEFAULT_OVERALL_WEIGHTS, **(weights or {})}
    return (float(w["jd"]), float(w["criteria"]), float(w["quality"]))
