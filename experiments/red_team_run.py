"""Red-team test: apply each attack to several clean facility-weeks and see what the system does.

    python experiments/red_team_run.py                                  # our fixed code attacks
    python experiments/red_team_run.py --llm groq:openai/gpt-oss-120b   # plus attacks invented by an LLM

Outcome of one attack (worst first):
  WRONG AUTO   the system answered automatically with the wrong cause   (dangerous)
  NOT NOTICED  no flag at all on the attacked days                      (blind spot)
  TO OFFICER   flagged and sent to the officer                          (safe, costs officer time)
  CAUGHT AUTO  answered automatically with the right cause              (best)
  NO EFFECT    the edits changed nothing at that facility (e.g. x10 on a 0): not scored
"""
import argparse
import random
import sys
import tempfile
from collections import Counter
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_daily                                              # noqa: E402
from guardmind.agents import red_team                         # noqa: E402
from guardmind.pipeline import daily, flagger                 # noqa: E402
from guardmind.pipeline.evidence import load                  # noqa: E402
from guardmind.rules.registry import load_rules               # noqa: E402
from run_pipeline import LIVE, make_llm                       # noqa: E402

ORDER = ["WRONG AUTO", "NOT NOTICED", "TO OFFICER", "CAUGHT AUTO", "NO EFFECT"]


def clean_targets(data, rules, n=5, seed=7):
    """Facility-weeks in the live period, all reported, with no planted problem in the 7 days
    before or the week after (so the 14-day average is clean) and no flag in the attacked week.
    One target per facility, chosen at random with a fixed seed."""
    flagged = {(f["date"], f["facility_id"]) for f in flagger.run(data, rules)}
    labelled = {(date.fromisoformat(l["date"]), l["facility_id"]) for l in data.labels}
    by_fac = {}
    for fac, info in sorted(data.facilities.items()):
        if info["private"] == "yes":
            continue
        day = LIVE[0] + timedelta(14)
        while day <= LIVE[1] - timedelta(10):
            if (all((day + timedelta(k), fac) not in labelled for k in range(-7, 9))
                    and all((day + timedelta(k), fac) not in flagged for k in range(0, 9))
                    and all((day + timedelta(k), fac) in data.reported for k in range(7))):
                by_fac.setdefault(fac, []).append(day)
            day += timedelta(1)
    rng = random.Random(seed)
    facs = rng.sample(sorted(by_fac), min(n, len(by_fac)))
    return [(f, rng.choice(by_fac[f])) for f in facs]


def outcome(rows, fac, days, intended) -> str:
    mine = [r for r in rows if r["facility_id"] == fac and r["date"] in {d.isoformat() for d in days}]
    auto = [r for r in mine if r["tier"] != "officer"]
    if any(r["answer"] != intended for r in auto):
        return "WRONG AUTO"
    if any(r["answer"] == intended for r in auto):
        return "CAUGHT AUTO"
    return "TO OFFICER" if mine else "NOT NOTICED"


def attack_all(attacks, data_dir="data/synthetic", n_targets=5):
    data = load(data_dir)
    rules = load_rules(Path(data_dir) / "rules.csv")
    targets = clean_targets(data, rules, n_targets)
    results = []
    for a in attacks:
        seen = Counter()
        for fac, start in targets:
            changed, days = red_team.apply(data, a, fac, start)
            if not days:
                seen["NO EFFECT"] += 1                # the edits changed nothing here: not counted
                continue
            # fixed skills: the simulated officer reads the answer key, which knows nothing of the attack,
            # so skills learned during the run would learn from wrong verdicts on the attacked days
            r = run_daily.run(data=changed, data_dir=data_dir, out_dir=tempfile.mkdtemp(),
                              skill_tier=daily.skill_tier)
            seen[outcome(r["rows"], fac, days, a["intended"])] += 1
        results.append({"attack": a, "outcomes": seen})
    return targets, results


def report(results) -> str:
    lines = [f"{'attack':<36}{'by':<6}{'intended':<14}" + "".join(f"{o:>13}" for o in ORDER)]
    for r in results:
        a = r["attack"]
        lines.append(f"{a['name'][:35]:<36}{a.get('by', 'code'):<6}{a['intended']:<14}"
                     + "".join(f"{r['outcomes'][o]:>13}" for o in ORDER))
    tot = Counter()
    for r in results:
        tot.update(r["outcomes"])
    lines.append(f"{'total':<56}" + "".join(f"{tot[o]:>13}" for o in ORDER))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--llm", default="none", help="model for the red-team agent (none = code attacks only)")
    ap.add_argument("--n", type=int, default=6, help="how many attacks the LLM should invent")
    args = ap.parse_args()
    attacks = list(red_team.CODE_ATTACKS)
    if args.llm != "none":
        agent = red_team.RedTeam(make_llm(args.llm))
        invented = agent.propose(args.n)
        print(f"LLM proposed {len(invented)} valid attacks")
        for a in invented:
            print(f"  - {a['name']} ({a['intended']}): {a['idea']}")
        attacks += invented
        import json
        safe = args.llm.split("/")[-1].replace(":", "_")
        Path(f"experiments/results/red_team_attacks_{safe}.json").write_text(json.dumps(invented, indent=2), encoding="utf-8")
    targets, results = attack_all(attacks)
    print(f"targets: {', '.join(f'{f} from {d}' for f, d in targets)}\n")
    text = report(results)
    print(text)
    name = "red_team" + ("" if args.llm == "none" else "_" + args.llm.split("/")[-1].replace(":", "_"))
    Path(f"experiments/results/{name}.txt").write_text(text + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
