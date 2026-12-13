"""Skill S001: late report.

A report is late when it arrives on a day after the day it is for.
This is an exact rule, so the skill needs no LLM and its confidence is 1.0.
"""
import csv
from datetime import date, datetime

SKILL_ID = "S001-late-report"
CASE_TYPE = "late_report"


def check(day: date, reported_at: str) -> dict | None:
    """Return a verdict if the report for `day` was late, else None."""
    if not reported_at:                      # no time recorded: not this skill's job
        return None
    received = datetime.strptime(reported_at, "%Y-%m-%d %H:%M").date()
    days_late = (received - day).days
    if days_late <= 0:
        return None
    return {"answer": CASE_TYPE, "days_late": days_late, "confidence": 1.0}


def scan(counts_path) -> set[tuple[str, str]]:
    """Run the skill over daily_counts.csv.

    Returns the (date, facility_id) pairs it flags as late.
    One facility sends all diseases together, so one pair = one case.
    """
    flagged = set()
    with open(counts_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            day = date.fromisoformat(row["date"])
            if check(day, row["reported_at"]):
                flagged.add((row["date"], row["facility_id"]))
    return flagged
