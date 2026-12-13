"""Skill sharing between districts: share the SKILLS, never the data.

A district packs its skills (rule, settings, how they did at home) into a small JSON file.
The receiving district never trusts the package: it re-tests every skill on its OWN
confirmed cases with the same skill tester, and only skills that pass are used.
A skill that raises even one false alarm there is retired in that district.
"""
import json
from datetime import date

from guardmind.skills import ghost_data, late_report, tester, typing_error
from guardmind.skills.skill_store import Skill, SkillStore

# skill_id -> (case type, may it leave cases for the next tier?, how to run it on a case, settings)
SHAREABLE = {
    late_report.SKILL_ID: ("late_report", False,
                           lambda c: late_report.check(c["date"], c["reported_at"]), {}),
    typing_error.SKILL_ID: ("typing_error", True,
                            lambda c: typing_error.check(c["evidence"]), {"MIN_RATIO": typing_error.MIN_RATIO}),
    ghost_data.SKILL_ID: ("ghost_data", True,
                          lambda c: ghost_data.check(c["evidence"]), {"MAX_CHANCE": ghost_data.MAX_CHANCE}),
}


def fires(skill_id, cases) -> set:
    """(date, facility) pairs where the skill gives an answer."""
    run = SHAREABLE[skill_id][2]
    return {(c["date"].isoformat(), c["facility"]) for c in cases
            if not c["evidence"].get("missing") and run(c)}


def test_skills(cases, labels_path, skill_ids=None) -> dict:
    """Run each skill on these cases and compare with the confirmed answers (the skill tester)."""
    out = {}
    for sid in skill_ids or SHAREABLE:
        case_type, allow_misses = SHAREABLE[sid][:2]
        truth = tester.load_answer_key(labels_path, case_type)
        days = {(c["date"].isoformat(), c["facility"]) for c in cases}
        result = tester.compare(fires(sid, cases), truth & days, allow_misses)
        out[sid] = {"caught": result["caught"], "planted": len(truth & days),
                    "false_alarms": len(result["false_alarms"]), "passed": result["passed"]}
    return out


def package(home: str, cases, labels_path, rules) -> dict:
    """What one district sends to another: skills and their home results, no data."""
    home_test = test_skills(cases, labels_path)
    versions = sorted({c["rule_version"] for c in cases})
    return {"from": home, "made_on": date.today().isoformat(), "skills": [
        {"skill_id": sid, "case_type": SHAREABLE[sid][0], "settings": SHAREABLE[sid][3],
         "tested_under_rules": versions, "home_test": home_test[sid]} for sid in SHAREABLE]}


def receive(pkg: dict, cases, labels_path, store: SkillStore | None = None) -> dict:
    """Re-test every shared skill on the receiving district's own cases; keep only those that pass."""
    store = store or SkillStore()
    ids = [s["skill_id"] for s in pkg["skills"] if s["skill_id"] in SHAREABLE]
    local = test_skills(cases, labels_path, ids)
    for s in pkg["skills"]:
        sid = s["skill_id"]
        if sid not in SHAREABLE:
            continue
        skill = Skill(f"{sid}@{pkg['from']}", s["case_type"], ",".join(s["tested_under_rules"]), None)
        store.add(skill)
        store.move(skill.skill_id, "shadow" if local[sid]["passed"] else "retired")
    accepted = [sid for sid in ids if local[sid]["passed"]]
    return {"local_test": local, "accepted": accepted, "store": store}


def skill_tier_with(accepted):
    """A pipeline skill tier that uses only the accepted skills (missing report is a plain fact)."""
    def tier(case):
        if case["evidence"].get("missing"):
            return ("missing_report", 1.0)
        for sid in accepted:
            verdict = SHAREABLE[sid][2](case)
            if verdict:
                return (verdict["answer"], 1.0)
        return None
    return tier


def save(pkg, path):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(pkg, f, indent=2)


def load(path) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)
