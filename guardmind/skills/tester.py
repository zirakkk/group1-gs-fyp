"""Skill tester: checks a skill against the answer key before it can leave draft.

A skill passes only with zero misses and zero false alarms.
Every skill is tested this way, so the same rules apply to all of them.
"""
import csv


def load_answer_key(labels_path, problem: str) -> set[tuple[str, str]]:
    """Return the (date, facility_id) pairs planted for one problem type."""
    with open(labels_path, newline="") as f:
        return {(r["date"], r["facility_id"])
                for r in csv.DictReader(f) if r["problem"] == problem}


def compare(flagged: set, truth: set) -> dict:
    """Compare what a skill flagged with the true cases."""
    caught = flagged & truth
    missed = truth - flagged
    false_alarms = flagged - truth
    return {
        "caught": len(caught),
        "missed": sorted(missed),
        "false_alarms": sorted(false_alarms),
        "passed": not missed and not false_alarms,
    }


def gate(store, skill, flagged: set, truth: set) -> dict:
    """First gate of the skill life cycle.

    Adds the skill as a draft, tests it, then moves it:
    passed -> shadow (runs beside officers, cannot answer yet)
    failed -> retired (kept in the archive, never used)
    """
    store.add(skill)
    result = compare(flagged, truth)
    store.move(skill.skill_id, "shadow" if result["passed"] else "retired")
    return result
