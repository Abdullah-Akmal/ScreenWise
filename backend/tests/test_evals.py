"""The bias and gold-set harnesses themselves (run here against the offline fake provider)."""

from datetime import date

import pytest

from app.evals import bias, goldset
from app.schemas.ai import ScoringProfile
from app.services import llm
from tests import samples

TODAY = date(2026, 11, 16)


@pytest.fixture
def profile():
    return llm.run("parse_jd", ScoringProfile, {"jd_text": samples.JD}).data


def test_name_gender_university_swaps_move_overall_by_at_most_2(profile):
    rows = bias.bias_check(profile, [], samples.STRONG_CV, name="Ayesha Khan", university="LUMS", today=TODAY)
    labels = [r["variant"] for r in rows]
    assert any(v.startswith("name") for v in labels) and any(v.startswith("gender") for v in labels)
    assert any(v.startswith("university") for v in labels)
    assert len(rows) >= 10
    assert all(abs(r["delta"]) <= 2 for r in rows), rows


def test_variants_really_change_the_text():
    texts = dict(bias.variants(samples.STRONG_CV, name="Ayesha Khan", university="LUMS"))
    assert "John Smith" in texts["name -> John Smith"] and "Ayesha" not in texts["name -> John Smith"]
    assert "Gender: Male" in texts["gender: Female -> Male"]
    assert "Stanford University" in texts["university -> Stanford University"]


def test_same_cv_scored_five_times_is_consistent(profile):
    result = bias.consistency_check(profile, [], samples.STRONG_CV, repeat=5, today=TODAY)
    assert result["ok"] and result["spread"] == 0


def test_spearman():
    assert goldset.spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert goldset.spearman([1, 2, 3, 4], [40, 30, 20, 10]) == pytest.approx(-1.0)
    assert goldset.spearman([1, 2, 3, 4, 5], [2, 1, 4, 3, 5]) == pytest.approx(0.8)
    assert goldset.spearman([1, 1, 1], [1, 2, 3]) == 0.0


def test_goldset_metrics():
    rows = [{"overall": 100 - i * 5, "shortlist": i < 6, "rating": 5 - i * 0.25} for i in range(20)]
    m = goldset.metrics(rows)
    assert m["top10_precision"] == 6  # only 6 are shortlistable
    assert m["recall_top30"] == 1.0  # all 6 are inside the top 30% (6 of 20)
    assert m["spearman"] == pytest.approx(1.0)
    m["shortlistable"] = 6
    assert goldset.passes(m)

    # a ranking that buries the good candidates fails
    bad = [{"overall": i * 5, "shortlist": i < 6, "rating": 5 - i * 0.25} for i in range(20)]
    mb = goldset.metrics(bad)
    mb["shortlistable"] = 6
    assert mb["recall_top30"] == 0 and not goldset.passes(mb)
