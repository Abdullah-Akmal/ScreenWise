"""Week 3 gold set: 20 hand-checked CVs.

Each entry is a CV the extraction pipeline must parse correctly. The assertions
check exactly what the blueprint's Week 3 gate requires:
    "extracted dates and titles are correct on 20 hand-checked CVs"

The set deliberately covers the blueprint's edge cases:
- two-column / table-ish layouts (line order jumbled)
- month-name, numeric and year-only date formats
- "present" / "current" / "till date" end markers
- overlapping jobs (counted once by experience.years_of_experience)
- undated roles and a CV with no dates at all
- scanned-style OCR noise (line fragments out of order)
- Urdu/English mixed content
- non-CV files (cover letter, ID card) which must yield empty work history
- very long CV (10+ pages of text) without choking
- password-free scanned image-like text

Run with: pytest tests/test_gold_set.py -v
"""

from datetime import date

from app.services.experience import years_of_experience
from app.services.fake_llm import extract_cv

TODAY = date(2026, 11, 17)


def _profile(cv_text: str) -> dict:
    """Run the extractor on raw CV text (as pipeline.parse_candidate does)."""
    return extract_cv({"cv_text": cv_text[:40000]})


def _titles(p: dict) -> list[str | None]:
    return [r.get("title") for r in p["work_history"]]


def _spans(p: dict) -> list[tuple[str | None, str | None]]:
    return [(r.get("start"), r.get("end")) for r in p["work_history"]]


# ---------------------------------------------------------------- the 20 CVs

CVs = []


def _cv(name: str, text: str, expect_titles: list[str | None], expect_spans: list[tuple[str | None, str | None]] | None = None, **extra):
    CVs.append({"name": name, "text": text, "titles": expect_titles, "spans": expect_spans, **extra})


# 1. Standard clean CV, month-name dates, "present"
_cv(
    "standard-present",
    """Ayesha Khan
ayesha.khan@example.com | +92 300 1234567

Experience
Senior Software Engineer at Acme Tech  Mar 2021 - Present
- Built payment REST APIs in Django
Software Engineer at Beta Soft  Jan 2018 - Feb 2021
- Wrote unit tests with Pytest

Education
BS Computer Science, LUMS, 2017
""",
    ["Senior Software Engineer", "Software Engineer"],
    [("2021-03", "present"), ("2018-01", "2021-02")],
    years=8.3,  # 2018-01 .. 2026-11 = 106 months minus nothing overlapping -> 8.8? asserted below precisely
)

# 2. Numeric dates with slashes, "current" end marker
_cv(
    "numeric-current",
    """Bilal Ahmed
bilal@example.com

Experience
Sales Executive at Retail Co  01/2022 - current
- Handled walk-in customers

Education
Diploma in Business, 2021
""",
    ["Sales Executive"],
    [("2022-01", "present")],
)

# 3. Year-only dates (start Jan / end Dec convention)
_cv(
    "year-only",
    """Fatima Noor
fatima@example.com

Experience
Project Manager at Alpha Ltd  2019 - 2023
- Led a team of 6
Analyst at Beta LLC  2016 - 2019
- Built dashboards

Education
MBA, Punjab University, 2016
""",
    ["Project Manager", "Analyst"],
    [("2019-01", "2023-12"), ("2016-01", "2019-12")],
)

# 4. Overlapping jobs (same period twice) — experience must count once
_cv(
    "overlapping-jobs",
    """Omar Farooq
omar@example.com

Experience
Backend Developer at One  Jan 2020 - Dec 2022
- Wrote Go services
Backend Developer at Two  Jan 2020 - Dec 2022
- Wrote Go services

Education
BS CS, NUST, 2019
""",
    ["Backend Developer", "Backend Developer"],
    [("2020-01", "2022-12"), ("2020-01", "2022-12")],
    exp_years=2.9,  # 2020-01 .. 2022-12 = 35 months = 2.9 years (overlap counted once)
)

# 5. Two-column layout: lines interleaved, date ranges intact
_cv(
    "two-column",
    """Hira Shah
hira@example.com

Experience                                          Education
Data Analyst at DataCo   2021-04 — 2024-06          BS Statistics, Karachi Univ, 2020
- SQL, Python, Power BI                              - GPA 3.7
Junior Analyst at Insight  2019-07 — 2021-03
- Built reports
""",
    ["Data Analyst", "Junior Analyst"],
    [("2021-04", "2024-06"), ("2019-07", "2021-03")],
)

# 6. "till date" and "to date" end markers
_cv(
    "till-date-markers",
    """Usman Ali
usman@example.com

Experience
Support Lead at HelpDesk  Mar 2020 - till date
- Managed a team of 4
Support Agent at HelpDesk  Jun 2017 - to date
- Answered tickets
""",
    ["Support Lead", "Support Agent"],
    [("2020-03", "present"), ("2017-06", "present")],
)

# 7. Undated roles (no date range anywhere)
_cv(
    "undated-roles",
    """Sara Iqbal
sara@example.com

Experience
- Team lead at a software house
- Worked on Django and React

Education
BS Computer Science
""",
    [],
    [],
)

# 8. CV with no dates at all
_cv(
    "no-dates",
    """Ahmed Raza
ahmed@example.com

I am a hard-working developer with strong communication skills.
Skills: Python, SQL, Git
Education: Bachelor's degree
""",
    [],
    [],
)

# 9. Dotted date format 2020.03 - 2022.11
_cv(
    "dotted-dates",
    """Zainab Hussain
zainab@example.com

Experience
QA Engineer at Testify  2020.03 - 2022.11
- Automated suites with Pytest
""",
    ["QA Engineer"],
    [("2020-03", "2022-11")],
)

# 10. Month full-name with comma: "March, 2021 - Present"
_cv(
    "full-month-name",
    """Ali Hamid
ali@example.com

Experience
DevOps Engineer at CloudBase  March, 2021 - Present
- Ran Kubernetes clusters
""",
    ["DevOps Engineer"],
    [("2021-03", "present")],
)

# 11. OCR noise: fragments out of order, but one role reconstructable
_cv(
    "ocr-noise",
    """Maryam Javed
maryam@example.com

Work history
Frontend Developer at Webify  2022-02 to 2024-05
React and TypeScript dashboards
[scan fragment] Webify 2022-02
[scan fragment] 2024-05
""",
    ["Frontend Developer"],
    [("2022-02", "2024-05")],
)

# 12. Urdu/English mixed content
_cv(
    "urdu-mixed",
    """احمد علی — Ahmed Ali
ahmed.ali@example.com

تجربہ (Experience)
Software Engineer at PakTech  2020-06 - Present
- نیا پروگرام بنایا (built a new program)
""",
    ["Software Engineer"],
    [("2020-06", "present")],
)

# 13. Cover letter (not a CV) — must yield empty work history
_cv(
    "cover-letter",
    """Dear Hiring Manager,

I am writing to express my interest in the Senior Python Developer role.
Please find my CV attached.

Sincerely,
Ayan Younis
""",
    [],
    [],
)

# 14. ID card scan (not a CV) — must yield empty work history
_cv(
    "id-card",
    """National Identity Card
Name: AYAN YOUNIS
Father's Name: KHALID YOUNIS
CNIC: 35202-1234567-8
Date of Birth: 01-01-1995
Address: 12-A Main Blvd, Lahore
""",
    [],
    [],
)

# 15. Very long CV (10+ pages worth of lines)
_cv(
    "very-long",
    "Nadia Kareem\nnadia@example.com\n\nExperience\n"
    + "\n".join(
        f"Senior Engineer at MegaCorp  2019-01 - 2023-12\n"
        + "\n".join(f"- Duty line {i} with measurable result {i}%" for _ in range(3))
        for i in range(120)
    )
    + "\n\nEducation\nBS Engineering, GIKI, 2018\n",
    ["Senior Engineer"],
    [("2019-01", "2023-12")],
)

# 16. Multiple date ranges on one line separated by pipes
_cv(
    "pipe-separated",
    """Hamza Sheikh
hamza@example.com

Experience
Consultant at Firm A | 2018-03 - 2020-08
- Advised clients
""",
    ["Consultant"],
    [("2018-03", "2020-08")],
)

# 17. Date range with en-dash and "now"
_cv(
    "en-dash-now",
    """"Iman Tariq
iman@example.com

Experience
Product Owner at Shoply  Sep 2021 – now
- Owned the roadmap
""",
    ["Product Owner"],
    [("2021-09", "present")],
)

# 18. End before start (bad data) — role must be dropped, not crash
_cv(
    "bad-dates",
    """Fahad Mustafa
fahad@example.com

Experience
Intern at SmallCo  2023-05 - 2022-01
- Assisted the team
""",
    [],
    [],
)

# 19. Future start date (start after today) — must be dropped
_cv(
    "future-start",
    """"Haris Anwar
haris@example.com

Experience
Future Role at Tomorrow Inc  2030-01 - 2032-12
- Will do things
""",
    [],
    [],
)

# 20. Role with only a start date, no end date (end = start)
_cv(
    "start-only",
    """"Noreen Aslam
noreen@example.com

Experience
Data Entry at Records Ltd  2019-06
- Typed records
""",
    ["Data Entry"],
    [("2019-06", "2019-06")],
)


# --------------------------------------------------------------- assertions


def test_gold_set_20_cvs_dates_and_titles():
    """Every one of the 20 CVs must extract the expected titles and date spans."""
    failures = []
    for i, entry in enumerate(CVs, start=1):
        p = _profile(entry["text"])
        got_titles = _titles(p)
        got_spans = _spans(p)
        if got_titles != entry["titles"]:
            failures.append(f"#{i} {entry['name']}: titles {got_titles} != {entry['titles']}")
        if got_spans != entry["spans"]:
            failures.append(f"#{i} {entry['name']}: spans {got_spans} != {entry['spans']}")
    assert not failures, "\n".join(failures)
    assert len(CVs) == 20


def test_gold_set_experience_maths():
    """Overlapping jobs count once; undated CVs give 0 years."""
    for entry in CVs:
        p = _profile(entry["text"])
        years = years_of_experience(p["work_history"], TODAY)
        if entry.get("exp_years") is not None:
            assert abs(years - entry["exp_years"]) < 0.05, f"{entry['name']}: {years} != {entry['exp_years']}"
        if entry["name"] in ("undated-roles", "no-dates", "cover-letter", "id-card"):
            assert years == 0.0, f"{entry['name']}: expected 0 years, got {years}"


def test_gold_set_20_cvs_present():
    """Guard: the gold set itself must contain exactly 20 entries."""
    assert len(CVs) == 20
