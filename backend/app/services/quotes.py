"""Evidence verification: a quote only counts if it is really in the CV."""

import re
import unicodedata

_TRANSLATE = str.maketrans(
    {
        "‘": "'", "’": "'", "“": '"', "”": '"',
        "–": "-", "—": "-", "‐": "-", "‑": "-",
        "•": " ", "·": " ", "●": " ", "▪": " ", " ": " ",
    }
)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKC", text).translate(_TRANSLATE).lower()
    return re.sub(r"\s+", " ", text).strip()


def quote_in_text(quote: str | None, normalized_text: str) -> bool:
    """True if the quote appears word for word in the CV (ignoring case and spacing).

    A quote with an ellipsis is accepted only if every piece is present.
    """
    if not quote or not quote.strip():
        return False
    pieces = [p for p in re.split(r"\.{3,}|…", quote) if p.strip()]
    if not pieces:
        return False
    for piece in pieces:
        p = normalize(piece).strip(" \"'-*.,;:")
        if len(p) < 2 or p not in normalized_text:
            return False
    return True
