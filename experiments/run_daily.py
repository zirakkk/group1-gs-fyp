"""End-to-end run: raw data -> flagger -> pipeline -> verifier -> reporter -> daily reports.

No answer key is used to make the cases: the flagger finds them in the raw data. The answer key
is used only to play the officer (who always gives the true cause) and to score the result.

    python experiments/run_daily.py                                   # code + memory only
    python experiments/run_daily.py --small qwen2.5-7b                # add the local LLM tier
    python experiments/run_daily.py --reporter groq:openai/gpt-oss-120b --show 2026-06-05
"""
import argparse
import csv
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import evaluate                                                     # noqa: E402
from guardmind.agents.reporter import Reporter                      # noqa: E402
from guardmind.escalation.router import Router                      # noqa: E402
from guardmind.memory.case_store import CaseStore                   # noqa: E402
from guardmind.pipeline import daily, emergency, flagger, verifier  # noqa: E402
from guardmind.pipeline.evidence import load                        # noqa: E402
from guardmind.rules.registry import load_rules                     # noqa: E402
from guardmind.skills.lifecycle import SkillLifecycle               # noqa: E402
from run_pipeline import CALIB, LIVE, cached, make_llm              # noqa: E402


def in_period(cases, period):
    return [c for c in cases if period[0] <= c["date"] <= period[1]]


def run(small="none", large="none", reporter_model="none", threshold=0.95, budget=50, audit=0.05,
        data_dir="data/synthetic", llm_factory=make_llm, out_dir="experiments/results", skill_tier=None,
        data=None):
    llm_factory = cached(llm_factory, Path(out_dir) / "llm_cache")
    data = data or load(data_dir)                  # a changed copy can be passed in (red-team tests)
    rules = load_rules(Path(data_dir) / "rules.csv")

    # 1. flagger: find the cases in the raw data
    cases = flagger.to_cases(flagger.run(data, rules), data, rules)
    calib, live = in_period(cases, CALIB), in_period(cases, LIVE)
    by_id = {c["id"]: c for c in cases}

    # 2. Gul's pipeline: skills -> memory -> LLMs -> officer
    store = CaseStore()
    memory = daily.MemoryTier(store)
    tiers = {"memory": memory}
    evidence_by_id = {c["id"]: c["evidence"] for c in cases}
    if small != "none":
        tiers["small_llm"] = daily.LLMTier(llm_factory(small), memory, evidence_by_id)
    if large != "none":
        tiers["large_llm"] = daily.LLMTier(llm_factory(large), memory, evidence_by_id)
    skills = None if skill_tier else SkillLifecycle()           # skills learned, tested and scoped during the run
    scalers = daily.calibrate(calib, tiers, store, skills=skills)
    ladder = [("skill", skill_tier or skills.tier)] + [(n, daily.Calibrated(t, scalers[n])) for n, t in tiers.items()]
    rows = daily.run_live(live, Router(ladder, threshold=threshold, large_llm_budget=budget, audit_rate=audit), store,
                          skills=skills)

    # 3. verifier on every automatic answer; 4. reporter on every problem found
    rep = Reporter(llm_factory(reporter_model) if reporter_model != "none" else None)
    alerts, stopped = [], 0
    for row in rows:
        case = by_id[row["case_id"]]
        row["verified"] = True
        if row["tier"] != "officer":
            check = verifier.verify(data, case, rules)
            if not check["ok"]:
                row.update(verified=False, tier="officer", answer=case["truth"])   # officer decides
                stopped += 1
        msg = rep.write(case, row["answer"], data.facilities[case["facility"]]["name"])
        if msg:
            alerts.append({"date": row["date"], "date_obj": case["date"], "facility_id": row["facility_id"],
                           "disease": case["evidence"]["flagged_disease"], "answer": row["answer"],
                           "decided_by": row["tier"], "message_source": msg["source"],
                           "en": msg["en"], "ur": msg["ur"]})

    # 5. score with evaluate.py: automatic answers only, so the officer's help is not counted
    auto = [{"date": by_id[r["case_id"]]["date"], "facility_id": r["facility_id"],
             "disease": by_id[r["case_id"]]["evidence"]["flagged_disease"], "answer": r["answer"]}
            for r in rows if r["tier"] != "officer"]
    labels = list(csv.DictReader(open(Path(data_dir) / "labels.csv", newline="", encoding="utf-8")))
    score = evaluate.score(auto, labels, *LIVE)

    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / "daily_alerts.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=[k for k in alerts[0] if k != "date_obj"], extrasaction="ignore")
        w.writeheader()
        w.writerows(alerts)
    return {"cases": cases, "live": live, "rows": rows, "alerts": alerts, "stopped": stopped, "score": score,
            "data": data, "rules": rules, "skills": skills}


def day_report(alerts, day: str) -> str:
    """The officer's report for one day, grouped by problem."""
    today = [a for a in alerts if a["date"] == day]
    lines = [f"# GuardMind-H daily report: {day}", "", f"{len(today)} alert(s)", ""]
    groups = defaultdict(list)
    for a in today:
        groups[a["answer"]].append(a)
    for answer, items in sorted(groups.items()):
        lines.append(f"## {answer.replace('_', ' ')} ({len(items)})")
        for a in items:
            lines += [f"- {a['en']}  _(decided by: {a['decided_by']})_", f"  - {a['ur']}"]
        lines.append("")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--small", default="none")
    ap.add_argument("--large", default="none")
    ap.add_argument("--reporter", default="none", help="model for the Reporter's wording (none = templates)")
    ap.add_argument("--threshold", type=float, default=0.95)
    ap.add_argument("--show", default="2026-06-05", help="day to print the officer's report for")
    args = ap.parse_args()
    r = run(args.small, args.large, args.reporter, args.threshold)

    rows = r["rows"]
    auto = [x for x in rows if x["tier"] != "officer"]
    print(f"flagged cases: {len(r['cases'])} (live period: {len(r['live'])})")
    print(f"answered automatically: {len(auto)} ({100 * len(auto) / len(rows):.1f}%), "
          f"correct: {sum(x['answer'] == x['truth'] for x in auto)}/{len(auto)}")
    print(f"stopped by the verifier: {r['stopped']}")
    print(f"alerts written: {len(r['alerts'])}  "
          f"({Counter(a['message_source'] for a in r['alerts'])})")
    print(f"decided by: {dict(Counter(x['tier'] for x in rows))}")
    print("\n=== evaluate.py on the automatic answers (live period) ===")
    print(evaluate.report(r["score"]))
    show = date.fromisoformat(args.show)
    text = emergency.emergency_report(r["alerts"], r["data"], r["rules"], show) or day_report(r["alerts"], args.show)
    Path("experiments/results/daily_report_example.md").write_text(text + "\n", encoding="utf-8")
    print("\n" + text)


if __name__ == "__main__":
    main()
