"""Years-of-experience maths. Code, not the AI, turns dates into years."""

import re
from datetime import date

PRESENT_WORDS = {"present", "current", "now", "till date", "to date", "ongoing"}


def parse_ym(value: str | None, today: date) -> tuple[int, int] | None:
    """Parse 'YYYY-MM', 'YYYY' or 'present' into (year, month)."""
    if not value:
        return None
    v = value.strip().lower()
    if v in PRESENT_WORDS:
        return (today.year, today.month)
    m = re.fullmatch(r"(\d{4})[-/.](\d{1,2})", v)
    if m:
        year, month = int(m.group(1)), int(m.group(2))
        if 1950 <= year <= today.year + 1 and 1 <= month <= 12:
            return (year, month)
        return None
    m = re.fullmatch(r"(\d{4})", v)
    if m and 1950 <= int(m.group(1)) <= today.year + 1:
        return (int(m.group(1)), 1)
    return None


def _idx(ym: tuple[int, int]) -> int:
    return ym[0] * 12 + (ym[1] - 1)


def role_interval(role: dict, today: date) -> tuple[int, int] | None:
    """A role as [start, end) in month indexes, or None if it has no usable start date."""
    start = parse_ym(role.get("start"), today)
    if start is None:
        return None
    end = parse_ym(role.get("end"), today) or start
    s, e = _idx(start), _idx(end)
    now = _idx((today.year, today.month))
    e = min(e, now)
    if e < s:
        return None
    return (s, max(e, s + 1))  # a role always counts at least one month


def merge(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for s, e in sorted(intervals):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def years_of_experience(roles: list[dict], today: date, indexes: list[int] | None = None) -> float:
    """Total years across roles, with overlapping jobs counted once.

    Pass `indexes` to count only some roles (the ones relevant to the JD).
    """
    picked = roles if indexes is None else [roles[i] for i in set(indexes) if 0 <= i < len(roles)]
    intervals = [iv for iv in (role_interval(r, today) for r in picked) if iv]
    months = sum(e - s for s, e in merge(intervals))
    return round(months / 12, 1)


def dated_role_count(roles: list[dict], today: date) -> int:
    return sum(1 for r in roles if role_interval(r, today))


def employment_gaps(roles: list[dict], today: date, min_months: int = 6) -> list[dict]:
    """Gaps between roles. Shown as information only, never deducted from a score."""
    merged = merge([iv for iv in (role_interval(r, today) for r in roles) if iv])
    gaps = []
    for (_, prev_end), (next_start, _) in zip(merged, merged[1:]):
        months = next_start - prev_end
        if months >= min_months:
            gaps.append(
                {
                    "from": f"{prev_end // 12}-{prev_end % 12 + 1:02d}",
                    "to": f"{next_start // 12}-{next_start % 12 + 1:02d}",
                    "months": months,
                }
            )
    return gaps
