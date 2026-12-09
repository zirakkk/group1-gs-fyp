"""Flagger: looks at every facility-day and raises a flag when something looks wrong.

It never decides the cause. It only says "look at this", and gives the evidence numbers.
All numbers come from evidence.py; thresholds come from the rule registry.
"""
import re
from datetime import date, timedelta

from guardmind.pipeline import evidence as ev
from guardmind.rules.registry import rules_for
from guardmind.skills import late_report

HISTORY_DAYS = 14          # skip the first 14 days: no normal level to compare with
EXTREME_AT = 4.5           # one count 4.5x its 14-day average or more (8x missed 11 of 32 typing errors)


def spike_threshold(rules, day, district) -> float:
    """Read the alert threshold from the rule text, e.g. 'outbreak alert at 2.5x ...' -> 2.5."""
    rule = rules_for(rules, day, district).base
    found = re.search(r"(?:to|at least|at) ([\d.]+)x", rule.change)
    if not found:
        raise ValueError(f"rule {rule.version} has no threshold: {rule.change!r}")
    return float(found.group(1))


def _flag(data, day, fac, disease, kind):
    return {"date": day, "facility_id": fac, "disease": disease, "flag": kind,
            "evidence": ev.evidence(data, day, fac, disease)}


def flag_day(data, rules, day, fac) -> list[dict]:
    """All flags for one facility on one day."""
    if (day, fac) not in data.reported:
        return [_flag(data, day, fac, "ALL", "missing_report")]
    flags = []
    if late_report.check(day, data.reported[(day, fac)]):
        flags.append(_flag(data, day, fac, "ALL", "late_report"))
    today = [data.counts[(day, fac, x)] for x in ev.DISEASES]
    for back in range(1, 8):
        if today == [data.counts.get((day - timedelta(back), fac, x)) for x in ev.DISEASES]:
            flags.append(_flag(data, day, fac, "ALL", "copied_day"))
            break
    limit = spike_threshold(rules, day, data.facilities[fac]["district"])
    for x in ev.DISEASES:
        ratio = ev.ratio_to_normal(data, day, fac, x)[2] or 0
        if ratio >= EXTREME_AT:
            flags.append(_flag(data, day, fac, x, "extreme_value"))
        yesterday = ev.ratio_to_normal(data, day - timedelta(1), fac, x)[2] or 0
        if ratio >= limit and yesterday >= limit:
            flags.append(_flag(data, day, fac, x, "spike"))
    return flags


def run(data, rules, first=None, last=None) -> list[dict]:
    """Flags for every facility on every day between first and last (whole data by default)."""
    days = sorted({d for (d, _) in data.reported})
    start = days[0] + timedelta(HISTORY_DAYS)
    first = max(first or start, start)
    last = last or days[-1]
    out, day = [], first
    while day <= last:
        for fac in sorted(data.facilities):
            out.extend(flag_day(data, rules, day, fac))
        day += timedelta(1)
    return out


def _answer_key(data) -> dict:
    """(day, facility, disease) -> true cause, from labels.csv. Outbreaks cover every day of
    their episode, at the main facility and at the neighbours listed as raised."""
    key = {}
    for lab in data.labels:
        day, fac, dis, problem = date.fromisoformat(lab["date"]), lab["facility_id"], lab["disease"], lab["problem"]
        if problem != "outbreak":
            key[(day, fac, dis)] = problem
            continue
        start, end = (date.fromisoformat(x) for x in re.findall(r"\d{4}-\d{2}-\d{2}", lab["details"])[:2])
        places = [fac] + re.findall(r"(F\d{3}) \(x", lab["details"])
        d = start
        while d <= end:
            for p in places:
                key[(d, p, dis)] = "outbreak"
            d += timedelta(1)
    return key


def to_cases(flags, data, rules) -> list[dict]:
    """Turn flags into pipeline cases (the same keys as daily.build_cases).
    One case per facility, day and disease; a day with two whole-day flags gives one case.
    truth is the answer key's cause, or no_problem when nothing was planted there."""
    key = _answer_key(data)
    cases, seen = [], set()
    for f in sorted(flags, key=lambda f: (f["date"], f["facility_id"], f["disease"])):
        day, fac, dis = f["date"], f["facility_id"], f["disease"]
        if (day, fac, dis) in seen:
            continue
        seen.add((day, fac, dis))
        info = data.facilities[fac]
        active = rules_for(rules, day, info["district"])
        truth = key.get((day, fac, dis)) or key.get((day, fac, "ALL")) or "no_problem"
        cases.append({"id": f"{f['flag']}-{day}-{fac}-{dis}", "date": day, "facility": fac,
                      "district": info["district"], "private": info["private"] == "yes",
                      "truth": truth, "evidence": f["evidence"],
                      "reported_at": data.reported.get((day, fac)),
                      "rule_version": active.base.version,
                      "emergency": active.emergency.version if active.emergency else None})
    return cases
