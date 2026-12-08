"""Emergency mode: switched on by the rule registry (e.g. E1 = flood in Pishin), not by hand.

During a declared emergency, late and missing reports are expected (roads, power, staff), so:
  1. triage: late/missing alerts from the emergency district become ONE summary line per day,
     and health alerts (outbreak, typing error, copied data) go to the top as urgent;
  2. silent facilities: a facility with no report for 2+ days in a row is a blind spot (an
     outbreak there could not be seen), so it is listed for a phone call or visit.
Outside an emergency nothing changes.
"""
from datetime import timedelta

from guardmind.rules.registry import rules_for

EXPECTED = {"late_report", "missing_report"}
URGENT = {"outbreak", "typing_error", "ghost_data"}
SILENT_DAYS = 2


def emergency_for(rules, day, district):
    """The emergency rule active for this district on this day, or None."""
    return rules_for(rules, day, district).emergency


def triage(alerts, rules, facilities, day: str) -> dict:
    """Split one day's alerts into urgent, expected (counted, not listed) and routine."""
    out = {"urgent": [], "routine": [], "expected": {}}
    for a in alerts:
        if a["date"] != day:
            continue
        district = facilities[a["facility_id"]]["district"]
        em = emergency_for(rules, a["date_obj"], district)
        if em and a["answer"] in EXPECTED:
            out["expected"].setdefault((district, em.version, em.emergency_type), []).append(a)
        elif em and a["answer"] in URGENT:
            out["urgent"].append(a)
        else:
            out["routine"].append(a)
    return out


def silent_facilities(data, rules, day, min_days=SILENT_DAYS) -> list[dict]:
    """Facilities in an emergency district with no report for min_days days in a row up to `day`."""
    out = []
    for fac, info in sorted(data.facilities.items()):
        if not emergency_for(rules, day, info["district"]):
            continue
        run = 0
        while (day - timedelta(run), fac) not in data.reported and run < 30:
            run += 1
        if run >= min_days:
            out.append({"facility_id": fac, "name": info["name"], "district": info["district"],
                        "days_without_report": run})
    return out


def emergency_report(alerts, data, rules, day) -> str | None:
    """The officer's report for a day with an active emergency, or None if there is none."""
    districts = sorted({i["district"] for i in data.facilities.values() if emergency_for(rules, day, i["district"])})
    if not districts:
        return None
    t = triage(alerts, rules, data.facilities, day.isoformat())
    lines = [f"# GuardMind-H daily report: {day} (EMERGENCY MODE)", ""]
    for d in districts:
        em = emergency_for(rules, day, d)
        lines.append(f"**{em.version}: {em.emergency_type} emergency in {d}.** Late and missing reports are expected; "
                     "health alerts are listed first.")
    lines += ["", f"## Urgent ({len(t['urgent'])})"]
    lines += [f"- {a['en']}\n  - {a['ur']}" for a in t["urgent"]] or ["- none"]
    silent = silent_facilities(data, rules, day)
    lines += ["", f"## Blind spots: no report for {SILENT_DAYS}+ days ({len(silent)})"]
    lines += [f"- {s['name']} ({s['district']}): no report for {s['days_without_report']} days. "
              "An outbreak here would not be seen: please phone or visit." for s in silent] or ["- none"]
    lines += ["", "## Expected during the emergency (not listed one by one)"]
    for (d, version, kind), items in sorted(t["expected"].items()):
        late = sum(a["answer"] == "late_report" for a in items)
        miss = sum(a["answer"] == "missing_report" for a in items)
        lines.append(f"- {d}: {miss} missing and {late} late report(s), expected during the {kind} ({version}).")
    if not t["expected"]:
        lines.append("- none")
    if t["routine"]:
        lines += ["", f"## Other districts ({len(t['routine'])})"]
        lines += [f"- {a['en']}" for a in t["routine"]]
    return "\n".join(lines)
