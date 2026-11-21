"""Blocks hiring criteria that mention protected attributes."""

import re

PROTECTED = {
    "age": r"\bage\b|\bage[ds]?\s*\d|years?\s+old|\byoung(er)?\b|\bolder\b|date\s+of\s+birth|\b(under|below|over|above)\s+\d{2}\s*(years?\s+of\s+age|yrs?\s+old)?$",
    "gender": r"\bgender\b|\b(fe)?males?\b|\bwom[ae]n\b|\bmen\b|\bgentlem[ae]n\b|\blad(y|ies)\b|\bgirls?\b|\bboys?\b",
    "marital status": r"\bmarital\b|\b(un)?married\b|\bsingle\s+(man|woman|person|status)\b|\bbachelor\s+(status|only)\b|\bdivorced\b",
    "family status": r"\bpregnan\w*|\bchildren\b|\bkids\b|\bmaternity\b",
    "religion": r"\breligio\w*|\bmuslims?\b|\bchristians?\b|\bhindus?\b|\bsikhs?\b|\bjewish\b|\bsect\b|\bshia\b|\bsunni\b|\bahmadi\w*",
    "ethnicity": r"\bethnic\w*|\bracial\b|\brace\b(?!\s+condition)|\bcaste\b|\btribe\b|\bskin\s+colou?r\b",
    "nationality": r"\bnationalit\w*|\bcitizens?\s+only\b|\bnative\s+born\b",
    "disability": r"\bdisabilit\w*|\bdisabled\b|\bhandicap\w*",
    "appearance": r"\bgood[\s-]looking\b|\battractive\b|\bphoto\b|\bheight\b|\bweight\b",
}
_COMPILED = {name: re.compile(pat, re.IGNORECASE) for name, pat in PROTECTED.items()}


def protected_attributes(text: str) -> list[str]:
    """Names of protected attributes a criterion mentions; empty when it is fine."""
    return [name for name, pat in _COMPILED.items() if pat.search(text)]
