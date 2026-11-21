"""Gold-set evaluation: how well the ranking agrees with real recruiters.

Layout, one folder per job:

    goldset/
      senior-python/
        jd.txt
        labels.csv      filename,shortlist,rating   (shortlist: yes/no, rating: 1-5)
        cvs/            the CV files named in labels.csv (pdf, docx or txt)

If two recruiters labelled the set, average their ratings and mark shortlist
"yes" when both would shortlist.

    python -m app.evals.goldset goldset/

Re-run whenever a prompt or model changes. If the numbers drop, don't ship the change.
"""

import csv
import sys
from pathlib import Path

from app.schemas.ai import ScoringProfile
from app.services import llm, pipeline
from app.services.extract_text import extract_text

TARGETS = {"top10_precision": 8, "recall_top30": 0.90, "spearman": 0.60}


def _ranks(values: list[float]) -> list[float]:
    """Average ranks (1 = smallest), ties share the mean rank."""
    order = sorted(range(len(values)), key=lambda i: values[i])
    ranks = [0.0] * len(values)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and values[order[j + 1]] == values[order[i]]:
            j += 1
        for k in range(i, j + 1):
            ranks[order[k]] = (i + j) / 2 + 1
        i = j + 1
    return ranks


def spearman(a: list[float], b: list[float]) -> float:
    """Spearman rank correlation between AI scores and recruiter ratings."""
    if len(a) < 2:
        return 0.0
    ra, rb = _ranks(a), _ranks(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    cov = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    va = sum((x - ma) ** 2 for x in ra) ** 0.5
    vb = sum((y - mb) ** 2 for y in rb) ** 0.5
    return cov / (va * vb) if va and vb else 0.0


def metrics(rows: list[dict]) -> dict:
    """`rows` are {"overall", "shortlist" (bool), "rating" (float)} for one job."""
    ranked = sorted(rows, key=lambda r: r["overall"], reverse=True)
    top10 = ranked[:10]
    yes = [r for r in rows if r["shortlist"]]
    cut = max(1, round(len(ranked) * 0.30))
    top30 = ranked[:cut]
    return {
        "candidates": len(rows),
        "top10_precision": sum(1 for r in top10 if r["shortlist"]),
        "recall_top30": (sum(1 for r in top30 if r["shortlist"]) / len(yes)) if yes else 1.0,
        "spearman": spearman([r["overall"] for r in rows], [r["rating"] for r in rows]),
    }


def passes(m: dict) -> bool:
    # With fewer than 10 "yes" candidates a top-10 precision of 8 is impossible, so scale it.
    return (
        m["top10_precision"] >= min(TARGETS["top10_precision"], m.get("shortlistable", 10))
        and m["recall_top30"] >= TARGETS["recall_top30"]
        and m["spearman"] >= TARGETS["spearman"]
    )


def evaluate_job(folder: Path) -> dict:
    profile = llm.run("parse_jd", ScoringProfile, {"jd_text": (folder / "jd.txt").read_text(encoding="utf-8")}).data
    rows = []
    with open(folder / "labels.csv", newline="", encoding="utf-8") as f:
        for label in csv.DictReader(f):
            path = folder / "cvs" / label["filename"]
            text = path.read_text(encoding="utf-8") if path.suffix == ".txt" else extract_text(path.read_bytes(), path.name)
            result = pipeline.score_cv_text(profile, [], text)
            rows.append(
                {
                    "filename": label["filename"],
                    "overall": result["overall"],
                    "shortlist": label["shortlist"].strip().lower() in ("yes", "y", "true", "1"),
                    "rating": float(label["rating"]),
                }
            )
    m = metrics(rows)
    m["shortlistable"] = sum(1 for r in rows if r["shortlist"])
    return m


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    if llm.is_fake():
        print("WARNING: no GEMINI_API_KEY set. This run uses the offline heuristic, not the real model.\n")
    ok = True
    for folder in sorted(p for p in Path(sys.argv[1]).iterdir() if (p / "labels.csv").exists()):
        m = evaluate_job(folder)
        good = passes(m)
        ok = ok and good
        print(
            f"{folder.name}: {m['candidates']} CVs | top-10 precision {m['top10_precision']} (target 8+) | "
            f"recall in top 30% {m['recall_top30']:.0%} (target 90%+) | Spearman {m['spearman']:.2f} (target 0.60+) | "
            f"{'PASS' if good else 'FAIL'}"
        )
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
