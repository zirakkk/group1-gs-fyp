"""Skill tester: checks a skill against the answer key before it can leave draft.

By default a skill passes only with zero misses and zero false alarms. A caller can pass
allow_misses=True, and then zero false alarms is enough. Who allows misses:
- skill sharing (guardmind/skills/sharing.py): yes for the typing-error and ghost-data skills,
  no for the late-report skill;
- the skill writer experiment (experiments/skill_writer_run.py): yes, and it also requires at
  least one catch;
- gate() passes allow_misses on from its caller (default False).
"""
import csv


def load_answer_key(labels_path, problem: str) -> set[tuple[str, str]]:
    """Return the (date, facility_id) pairs planted for one problem type."""
    with open(labels_path, newline="", encoding="utf-8") as f:
        return {(r["date"], r["facility_id"])
                for r in csv.DictReader(f) if r["problem"] == problem}


def compare(flagged: set, truth: set, allow_misses: bool = False) -> dict:
    """Compare what a skill flagged with the true cases."""
    caught = flagged & truth
    missed = truth - flagged
    false_alarms = flagged - truth
    return {
        "caught": len(caught),
        "missed": sorted(missed),
        "false_alarms": sorted(false_alarms),
        "passed": not false_alarms and (allow_misses or not missed),
    }


def gate(store, skill, flagged: set, truth: set, allow_misses: bool = False) -> dict:
    """First gate of the skill life cycle.

    Adds the skill as a draft, tests it, then moves it:
    passed -> shadow (runs beside officers, cannot answer yet)
    failed -> retired (kept in the archive, never used)
    """
    store.add(skill)
    result = compare(flagged, truth, allow_misses)
    store.move(skill.skill_id, "shadow" if result["passed"] else "retired")
    return result
