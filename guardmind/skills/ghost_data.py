"""Skill S003: ghost data (a day copied from an earlier day).

Fires only when all 3 counts equal a day in the past week, such a match is very
unlikely by chance (below MAX_CHANCE), and no disease is raised (so it is not an
outbreak day). Small-count matches are left for the next tier.
"""
from datetime import date

from guardmind.pipeline.evidence import evidence

SKILL_ID = "S003-ghost-data"
CASE_TYPE = "ghost_data"
MAX_CHANCE = 0.0018


def check(ev: dict) -> dict | None:
    if ev.get("missing") or not ev.get("all_counts_same_as_days_back"):
        return None
    if ev["copy_chance"] < MAX_CHANCE and all((v["ratio"] or 0) < 2 for v in ev["diseases"].values()):
        return {"answer": CASE_TYPE, "confidence": 1.0,
                "copied_from_days_back": ev["all_counts_same_as_days_back"]}
    return None


def scan(data, first: date, last: date) -> set[tuple[str, str]]:
    return {(d.isoformat(), f) for (d, f) in data.reported
            if first <= d <= last and check(evidence(data, d, f, "ALL"))}
