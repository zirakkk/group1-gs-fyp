"""Normal mode vs emergency mode, day by day, for every day with a declared emergency.

Counts what the officer has to read: in normal mode every alert is its own line; in emergency
mode late/missing reports from the emergency district become one summary line, health alerts go
first, and facilities silent for 2+ days are listed as blind spots.
"""
import sys
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_daily                                     # noqa: E402
from guardmind.pipeline import emergency             # noqa: E402
from run_pipeline import LIVE                        # noqa: E402


def compare(r) -> list[dict]:
    data, rules, alerts = r["data"], r["rules"], r["alerts"]
    out, day = [], LIVE[0]
    while day <= LIVE[1]:
        districts = {i["district"] for i in data.facilities.values() if emergency.emergency_for(rules, day, i["district"])}
        if districts:
            t = emergency.triage(alerts, rules, data.facilities, day.isoformat())
            out.append({"date": day.isoformat(),
                        "normal_lines": sum(a["date"] == day.isoformat() for a in alerts),
                        "emergency_lines": len(t["urgent"]) + len(t["routine"]) + len(t["expected"]),
                        "urgent": len(t["urgent"]),
                        "expected_grouped": sum(len(v) for v in t["expected"].values()),
                        "blind_spots": len(emergency.silent_facilities(data, rules, day))})
        day += timedelta(1)
    return out


def main():
    rows = compare(run_daily.run())
    head = f"{'date':<12}{'normal lines':>13}{'emergency lines':>16}{'urgent':>8}{'grouped':>9}{'blind spots':>12}"
    lines = [head] + [f"{x['date']:<12}{x['normal_lines']:>13}{x['emergency_lines']:>16}{x['urgent']:>8}"
                      f"{x['expected_grouped']:>9}{x['blind_spots']:>12}" for x in rows]
    tot = {k: sum(x[k] for x in rows) for k in rows[0] if k != "date"}
    lines.append(f"{'total':<12}{tot['normal_lines']:>13}{tot['emergency_lines']:>16}{tot['urgent']:>8}"
                 f"{tot['expected_grouped']:>9}{tot['blind_spots']:>12}")
    text = "\n".join(lines)
    print(text)
    Path("experiments/results/emergency_compare.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
