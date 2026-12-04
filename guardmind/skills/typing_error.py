"""Skill S002: typing error (an extra zero).

Fires only when the case clearly looks like an extra zero and not like an outbreak:
the count ends in 0, dividing it by 10 gives a normal value, it is far above normal,
no neighbour is raised and yesterday was normal. Anything less clear is left
for the next tier, so the skill never raises a false alarm.
"""
from datetime import date, timedelta

from guardmind.pipeline.evidence import DISEASES, evidence

SKILL_ID = "S002-typing-error"
CASE_TYPE = "typing_error"
MIN_RATIO = 4.5


def check(ev: dict) -> dict | None:
    x = ev.get("flagged_disease")
    if ev.get("missing") or x not in ev.get("diseases", {}):
        return None
    v = ev["diseases"][x]
    if (ev["extra_zero"] and (v["ratio"] or 0) >= MIN_RATIO
            and v["neighbours_raised"].startswith("0 ") and (v["yesterday_ratio"] or 0) < 2):
        return {"answer": CASE_TYPE, "confidence": 1.0, "likely_true_count": v["count"] // 10}
    return None


def scan(data, first: date, last: date) -> set[tuple[str, str]]:
    """(date, facility) pairs the skill flags between two dates, for the skill tester."""
    out = set()
    for (d, f) in data.reported:
        if first <= d <= last:
            for x in DISEASES:
                if check(evidence(data, d, f, x)):
                    out.add((d.isoformat(), f))
    return out
