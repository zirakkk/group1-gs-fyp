"""Do skills travel? Quetta+Pishin share their skills with Zhob (a different district).

1. Quetta+Pishin pack their skills (no data) after testing them on their own calibration cases.
2. Zhob re-tests every skill on ITS OWN calibration cases; only skills that pass are used.
3. Zhob's live period is run three ways: no shared skills, shared + re-tested, shared untested.
"""
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_daily                                          # noqa: E402
from guardmind.pipeline import evidence as ev, flagger    # noqa: E402
from guardmind.rules.registry import load_rules           # noqa: E402
from guardmind.skills import sharing                      # noqa: E402
from run_pipeline import CALIB                            # noqa: E402

HOME, NEW = "data/synthetic", "data/district_zhob"


def calib_cases(data_dir):
    data, rules = ev.load(data_dir), load_rules(f"{data_dir}/rules.csv")
    return [c for c in flagger.to_cases(flagger.run(data, rules), data, rules) if c["date"] <= CALIB[1]]


def main(out_dir="experiments/results"):
    pkg = sharing.package("Quetta+Pishin", calib_cases(HOME), f"{HOME}/labels.csv", None)
    sharing.save(pkg, Path(out_dir) / "skill_package_quetta_pishin.json")
    got = sharing.receive(pkg, calib_cases(NEW), f"{NEW}/labels.csv")

    lines = ["skill               home (caught/planted, false alarms)   Zhob re-test                  decision"]
    for s in pkg["skills"]:
        h, z = s["home_test"], got["local_test"][s["skill_id"]]
        lines.append(f"{s['skill_id']:<20}{h['caught']:>3}/{h['planted']:<3} FA {h['false_alarms']:<27}"
                     f"{z['caught']:>3}/{z['planted']:<3} FA {z['false_alarms']:<19}"
                     f"{'use' if z['passed'] else 'retire in Zhob'}")
    lines += ["", "Zhob live period             automatic        wrong"]
    for name, ids in [("no shared skills", []), ("shared, re-tested", got["accepted"]),
                      ("shared, NOT re-tested", list(sharing.SHAREABLE))]:
        r = run_daily.run(data_dir=NEW, out_dir="/tmp/skill_sharing", skill_tier=sharing.skill_tier_with(ids))
        auto = [x for x in r["rows"] if x["tier"] != "officer"]
        wrong = Counter(f"{x['truth']} called {x['answer']}" for x in auto if x["answer"] != x["truth"])
        lines.append(f"{name:<29}{len(auto):>3}/{len(r['rows'])} ({100 * len(auto) / len(r['rows']):.0f}%)"
                     f"{sum(wrong.values()):>9}  {dict(wrong) or ''}")
    text = "\n".join(lines)
    print(text)
    (Path(out_dir) / "skill_sharing.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
