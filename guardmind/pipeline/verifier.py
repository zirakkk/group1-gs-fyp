"""Verifier: recomputes a case's numbers from the raw data and compares them, before any answer
is reported. It never trusts the case: every number must match what the data says now.

A mismatch means a bug, data that changed after the case was made, or a case someone tampered
with. Such a case must not be reported automatically; it goes to the officer.
"""
from guardmind.pipeline import evidence as ev
from guardmind.rules.registry import rules_for

TOLERANCE = 0.01          # rounding room for averages and ratios


def _compare(expected, got, path, out):
    """Walk both values together and record every place where they differ."""
    if isinstance(expected, dict) and isinstance(got, dict):
        for k in sorted(set(expected) | set(got)):
            if k not in got:
                out.append({"field": f"{path}{k}", "expected": expected[k], "got": "(missing)"})
            elif k not in expected:
                out.append({"field": f"{path}{k}", "expected": "(not in data)", "got": got[k]})
            else:
                _compare(expected[k], got[k], f"{path}{k}.", out)
        return
    if isinstance(expected, list) and isinstance(got, list) and len(expected) == len(got):
        for i, (e, g) in enumerate(zip(expected, got)):
            _compare(e, g, f"{path}{i}.", out)
        return
    same = expected == got
    if (not same and isinstance(expected, (int, float)) and isinstance(got, (int, float))
            and not isinstance(expected, bool) and not isinstance(got, bool)):
        same = abs(expected - got) <= TOLERANCE
    if not same:
        out.append({"field": path.rstrip("."), "expected": expected, "got": got})


def verify(data, case, rules=None) -> dict:
    """{"ok": True} if every number in the case matches the raw data, else the list of mismatches."""
    fac, day = case.get("facility"), case.get("date")
    if fac not in data.facilities or day is None:
        return {"ok": False, "mismatches": [{"field": "facility/date", "expected": "a known facility and a date",
                                             "got": (fac, day)}]}
    got = case.get("evidence")
    if not isinstance(got, dict) or "flagged_disease" not in got:
        return {"ok": False, "mismatches": [{"field": "evidence", "expected": "evidence numbers", "got": got}]}

    mismatches = []
    _compare(ev.evidence(data, day, fac, got["flagged_disease"]), got, "evidence.", mismatches)
    checks = {"reported_at": data.reported.get((day, fac)),
              "district": data.facilities[fac]["district"],
              "private": data.facilities[fac]["private"] == "yes"}
    if rules is not None:
        active = rules_for(rules, day, data.facilities[fac]["district"])
        checks["rule_version"] = active.base.version
        checks["emergency"] = active.emergency.version if active.emergency else None
    for field, expected in checks.items():
        if field in case and case[field] != expected:
            mismatches.append({"field": field, "expected": expected, "got": case[field]})
    return {"ok": True} if not mismatches else {"ok": False, "mismatches": mismatches}
