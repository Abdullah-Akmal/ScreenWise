"""Hybrid skill matching, steps 1 and 2: exact + synonyms, then embedding similarity.

Step 3 (the AI confirming with a quoted line) happens in the evaluation call;
the results here are passed to it as hints and used as a verifiable fallback.
"""

import re

from app.config import settings
from app.services.embeddings import cosine, embed


def skill_pattern(term: str) -> re.Pattern:
    """Whole-term match that handles names like C++, C#, .NET and Node.js."""
    return re.compile(r"(?<![A-Za-z0-9])" + re.escape(term.strip()) + r"(?![A-Za-z0-9+#])", re.IGNORECASE)


def find_exact_line(terms: list[str], text: str) -> str | None:
    """The first CV line that literally contains the skill or one of its synonyms."""
    patterns = [skill_pattern(t) for t in terms if t and t.strip()]
    best: str | None = None
    for line in text.splitlines():
        stripped = line.strip(" \t-•*·●▪")
        if not stripped:
            continue
        if any(p.search(stripped) for p in patterns):
            # Prefer a descriptive line (a bullet) over a bare skills list.
            if len(stripped) > 45:
                return stripped[:300]
            best = best or stripped[:300]
    return best


def prematch(skills: list[dict], cv_text: str, candidate_phrases: list[str]) -> dict[str, dict]:
    """For each JD skill: the literal CV line (if any) and semantically similar CV phrases.

    `skills` are {"name", "synonyms"} dicts; `candidate_phrases` are the skill
    strings extracted from the CV.
    """
    result: dict[str, dict] = {}
    names = [s["name"] for s in skills]
    phrases = list(dict.fromkeys(p.strip() for p in candidate_phrases if p and p.strip()))[:200]

    unmatched = []
    for s in skills:
        line = find_exact_line([s["name"], *s.get("synonyms", [])], cv_text)
        result[s["name"]] = {"exact_line": line, "similar": []}
        if line is None:
            unmatched.append(s["name"])

    if unmatched and phrases:
        try:
            vectors = embed(unmatched + phrases)
        except Exception:
            return result  # embeddings are a hint; scoring still works without them
        skill_vecs, phrase_vecs = vectors[: len(unmatched)], vectors[len(unmatched) :]
        for name, sv in zip(unmatched, skill_vecs):
            scored = sorted(((cosine(sv, pv), p) for pv, p in zip(phrase_vecs, phrases)), reverse=True)
            result[name]["similar"] = [p for sim, p in scored[:3] if sim >= settings.embed_similarity_threshold]
    assert set(result) == set(names)
    return result
