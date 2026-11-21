"""PII removal. Runs before any CV text reaches the scoring prompt.

Strips name, contact details, date of birth / age, gender, marital status,
religion, nationality, ID numbers and address. The original text is kept
only for display to the recruiter.
"""

import re

TAG = "[REDACTED]"

# Whole "Label: value" lines that carry a protected attribute.
_LABELS = [
    r"date\s+of\s+birth",
    r"d\.?o\.?b\.?",
    r"birth\s*date",
    r"born(?:\s+on)?",
    r"age",
    r"gender",
    r"sex",
    r"marital\s+status",
    r"religion",
    r"sect",
    r"nationality",
    r"citizenship",
    r"domicile",
    r"c\.?n\.?i\.?c\.?(?:\s*(?:no|number|#))?\.?",
    r"n\.?i\.?c\.?(?:\s*(?:no|number|#))?\.?",
    r"national\s+id(?:\s*(?:no|number|#))?\.?",
    r"passport(?:\s*(?:no|number|#))?\.?",
    r"(?:permanent\s+|present\s+|current\s+|postal\s+|home\s+|residential\s+|mailing\s+)?address",
    r"father(?:'|’)?s?\s+name",
    r"husband(?:'|’)?s?\s+name",
    r"name",
    r"full\s+name",
]
_LABEL_LINE = re.compile(
    r"^(\s*(?:[-•*·]\s*)?)(" + "|".join(_LABELS) + r")\s*[:\-–]\s*\S.*$",
    re.IGNORECASE | re.MULTILINE,
)

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_URL = re.compile(r"(?:https?://|www\.)\S+|\b(?:linkedin\.com|github\.com|facebook\.com|instagram\.com)/\S+", re.I)
_PHONE = re.compile(r"(?<![\w.])\+?\d[\d\s().-]{8,16}\d(?![\w.])")
_CNIC = re.compile(r"\b\d{5}-?\d{7}-?\d\b")
_DOB = re.compile(
    r"\b(?:\d{1,2}[-/.\s](?:\d{1,2}|[A-Za-z]{3,9})[-/.\s](?:19|20)\d{2})\b(?=.{0,20}(?:birth|born))|"
    r"(?:birth|born).{0,20}\b(?:\d{1,2}[-/.\s](?:\d{1,2}|[A-Za-z]{3,9})[-/.\s,]+(?:19|20)\d{2})\b",
    re.IGNORECASE,
)
_AGE = re.compile(r"\b(?:aged?\s*[:\-]?\s*\d{2}|\d{2}\s*(?:years|yrs)[\s-]*old)\b", re.IGNORECASE)
_STANDALONE = re.compile(
    r"\b(?:male|female|married|unmarried|single\s*\(marital\)|muslim|christian|hindu|sikh|"
    r"islam|pakistani\s+national|indian\s+national)\b",
    re.IGNORECASE,
)
# A year range like 2019-2022 must survive: it is work history, not a phone number.
_YEAR_RANGE = re.compile(r"^\s*(?:19|20)\d{2}\s*[-–—to]+\s*(?:(?:19|20)\d{2}|present)\s*$", re.I)


_YEAR = re.compile(r"(?<!\d)(?:19|20)\d{2}(?!\d)")


def _is_dates_not_phone(s: str) -> bool:
    """'2019-03 - 2022-05' and '2019 - 2022' are work dates; keep them."""
    if _YEAR_RANGE.match(s) or len(_YEAR.findall(s)) >= 2:
        return True
    return sum(c.isdigit() for c in s) < 9


def _name_patterns(name: str | None) -> list[re.Pattern]:
    if not name:
        return []
    parts = [p for p in re.split(r"[\s,.]+", name.strip()) if len(p) >= 3]
    pats = []
    if len(name.strip()) >= 3:
        pats.append(re.compile(r"\b" + r"\s+".join(map(re.escape, name.split())) + r"\b", re.IGNORECASE))
    for p in parts:
        pats.append(re.compile(r"\b" + re.escape(p) + r"\b", re.IGNORECASE))
    return pats


def redact(text: str, name: str | None = None) -> str:
    """Return `text` with personal and protected details replaced by [REDACTED]."""
    if not text:
        return ""
    out = _LABEL_LINE.sub(lambda m: f"{m.group(1)}{TAG}", text)
    out = _EMAIL.sub(TAG, out)
    out = _URL.sub(TAG, out)
    out = _CNIC.sub(TAG, out)
    out = _DOB.sub(TAG, out)
    out = _AGE.sub(TAG, out)
    out = _PHONE.sub(lambda m: m.group(0) if _is_dates_not_phone(m.group(0)) else TAG, out)
    out = _STANDALONE.sub(TAG, out)
    for pat in _name_patterns(name):
        out = pat.sub(TAG, out)
    # Collapse runs created by overlapping rules.
    out = re.sub(r"(?:\[REDACTED\][ \t,|/]*){2,}", TAG + " ", out)
    return out
