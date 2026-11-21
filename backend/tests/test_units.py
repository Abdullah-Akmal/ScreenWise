"""Experience maths, redaction, quote verification, criteria guard and text extraction."""

from datetime import date

import pytest

from app.services import experience
from app.services.criteria_guard import protected_attributes
from app.services.extract_text import ExtractionError, extract_text, unzip_cvs
from app.services.quotes import normalize, quote_in_text
from app.services.redact import redact
from app.services.skill_match import find_exact_line, prematch
from tests import samples

TODAY = date(2026, 11, 16)


def role(start, end):
    return {"title": "Engineer", "start": start, "end": end, "bullets": []}


def test_years_merge_overlapping_jobs():
    roles = [role("2020-01", "2022-01"), role("2021-01", "2023-01")]  # one year of overlap
    assert experience.years_of_experience(roles, TODAY) == 3.0


def test_years_present_and_relevant_subset():
    roles = [role("2022-11", "present"), role("2018-11", "2022-11")]
    assert experience.years_of_experience(roles, TODAY) == 8.0
    assert experience.years_of_experience(roles, TODAY, [0]) == 4.0
    assert experience.years_of_experience(roles, TODAY, []) == 0.0
    assert experience.years_of_experience(roles, TODAY, [7]) == 0.0  # a bad index from the model is ignored


def test_years_ignore_undated_and_future_roles():
    roles = [role(None, None), role("garbage", "2020-01"), role("2031-01", "2032-01"), role("2024-11", "2025-11")]
    assert experience.years_of_experience(roles, TODAY) == 1.0
    assert experience.dated_role_count(roles, TODAY) == 1


def test_gaps_are_reported_not_scored():
    roles = [role("2018-01", "2019-01"), role("2020-06", "2022-01")]
    assert experience.employment_gaps(roles, TODAY) == [{"from": "2019-01", "to": "2020-06", "months": 17}]


def test_redaction_strips_protected_details():
    out = redact(samples.STRONG_CV, "Ayesha Khan")
    for secret in ("Ayesha", "Khan", "ayesha.khan@example.com", "300 1234567", "1994", "Female", "Married"):
        assert secret not in out, secret
    # the evidence the scorer needs is untouched
    assert "Built payment REST APIs in Django serving 2M requests per day" in out
    assert "Mar 2021 - Present" in out and "Jan 2018 - Feb 2021" in out
    assert "BS in Computer Science" in out


def test_redaction_keeps_work_dates_and_removes_ids():
    text = "Developer 2019-03 - 2022-05\nAnalyst 2016 - 2019\nCNIC: 35202-1234567-1\nReligion: Islam\nCall 0300-1234567\nAge: 29"
    out = redact(text)
    assert "2019-03 - 2022-05" in out and "2016 - 2019" in out
    for secret in ("35202", "Islam", "0300", "29"):
        assert secret not in out, secret


def test_quote_verification():
    cv = normalize("Built payment  APIs in Django\nserving 2M requests/day. Led a team of 4.")
    assert quote_in_text("built payment apis in django serving 2M requests/day", cv)
    assert quote_in_text("Built payment APIs ... Led a team of 4", cv)
    assert not quote_in_text("Built payment APIs in Flask", cv)
    assert not quote_in_text("", cv) and not quote_in_text(None, cv)
    assert not quote_in_text("Built payment APIs ... managed 20 engineers", cv)


def test_skill_exact_match_handles_symbols():
    assert find_exact_line(["C++"], "Skills: C, C++, Java") is not None
    assert find_exact_line(["C"], "Wrote C++ services") is None
    assert find_exact_line(["Java"], "JavaScript developer") is None
    assert find_exact_line(["JS", "JavaScript"], "Built dashboards in JavaScript and React for 3 clients") is not None
    hints = prematch([{"name": "Django", "synonyms": ["DRF"]}, {"name": "AWS", "synonyms": []}], "Built APIs with DRF", ["Azure"])
    assert hints["Django"]["exact_line"] == "Built APIs with DRF" and hints["AWS"]["exact_line"] is None


@pytest.mark.parametrize(
    "text",
    [
        "Must be under 30 years old", "Male candidates only", "Unmarried preferred", "Must be Muslim",
        "Age 25-35", "Female", "Pakistani nationality", "No disability", "Young and energetic",
    ],
)
def test_protected_criteria_are_flagged(text):
    assert protected_attributes(text)


@pytest.mark.parametrize(
    "text",
    [
        "Has led a team of 3 or more", "Fintech or banking experience", "Client-facing role",
        "Has shipped a mobile app to the Play Store", "Minimum 5 years of experience", "Bachelor's degree",
        "Experience debugging race conditions", "Built single-page applications", "Managed a team", "Based in Lahore",
    ],
)
def test_normal_criteria_are_allowed(text):
    assert protected_attributes(text) == []


def test_extract_docx_and_pdf():
    assert "Built payment REST APIs in Django" in extract_text(samples.docx_bytes(samples.STRONG_CV), "cv.docx")
    assert "Built payment REST APIs in Django" in extract_text(samples.pdf_bytes(samples.STRONG_CV), "cv.pdf")


def test_extract_scanned_pdf_uses_ocr():
    import pymupdf as fitz

    src = fitz.open(stream=samples.pdf_bytes("Senior Python Developer\nBuilt payment systems in Django\n" * 3), filetype="pdf")
    pix = src[0].get_pixmap(dpi=200)
    scanned = fitz.open()
    page = scanned.new_page(width=src[0].rect.width, height=src[0].rect.height)
    page.insert_image(page.rect, pixmap=pix)  # an image-only page, like a scanned CV
    assert "Django" in extract_text(scanned.tobytes(), "scan.pdf")


def test_extract_bad_files_give_clear_reasons():
    with pytest.raises(ExtractionError, match="password"):
        extract_text(samples.pdf_bytes("secret", password="pw"), "locked.pdf")
    with pytest.raises(ExtractionError, match="corrupt"):
        extract_text(b"%PDF-1.4 this is not really a pdf", "broken.pdf")
    with pytest.raises(ExtractionError, match="corrupt"):
        extract_text(b"not a docx", "broken.docx")
    with pytest.raises(ExtractionError, match="Unsupported"):
        extract_text(b"hello", "notes.txt")
    with pytest.raises(ExtractionError, match="empty"):
        extract_text(b"", "empty.pdf")


def test_unzip_skips_junk():
    import io
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("cvs/a.docx", samples.docx_bytes(samples.STRONG_CV))
        zf.writestr("cvs/b.pdf", samples.pdf_bytes(samples.WEAK_CV))
        zf.writestr("__MACOSX/._a.docx", b"junk")
        zf.writestr("readme.txt", b"ignore me")
    assert [n for n, _ in unzip_cvs(buf.getvalue(), 500)] == ["a.docx", "b.pdf"]
    with pytest.raises(ExtractionError):
        unzip_cvs(b"not a zip", 500)


def test_unzip_rejects_excessive_uncompressed_payload(monkeypatch):
    import io
    import zipfile
    from app.services import extract_text as extractor

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("large.docx", b"x" * 11)
    monkeypatch.setattr(extractor, "MAX_UNZIPPED_BYTES", 10)
    with pytest.raises(ExtractionError, match="uncompressed"):
        unzip_cvs(buf.getvalue(), 500)
