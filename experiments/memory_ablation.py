"""Memory ablation: our filtered memory vs G-Memory-style memory (no LLM, runs in seconds).

Memory alone answers each hard live case (those the skills pass on) with the cause of the
best-matching confirmed case. Four variants:
  ours           hard filters (flag type, rule version, emergency mode) + minimum match 0.6
  no_min_match   hard filters, but always answer with the best match
  no_rule_filter flag-type filter only (rule version and emergency mode ignored) + minimum match
  gmemory_style  no hard filters, always answer (like G-Memory, which always returns something)
Every case is confirmed by the officer afterwards and added to memory, in date order.

Run:  python experiments/memory_ablation.py
"""
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from guardmind.memory.case_store import CaseStore                  # noqa: E402
from guardmind.memory.retrieval import retrieve                    # noqa: E402
from guardmind.pipeline import daily                               # noqa: E402
from guardmind.pipeline.evidence import load                       # noqa: E402
from guardmind.rules.registry import load_rules                    # noqa: E402
from run_pipeline import CALIB, LIVE                               # noqa: E402

VARIANTS = {
    "ours":           {"type": True, "rule": True, "min_score": 0.6},
    "no_min_match":   {"type": True, "rule": True, "min_score": 0.0},
    "no_rule_filter": {"type": True, "rule": False, "min_score": 0.6},
    "gmemory_style":  {"type": False, "rule": False, "min_score": 0.0},
}


def pool_for(store, case, v):
    pool = [m for m in store.cases if m.data_date < case["date"] and m.true_cause is not None]
    if v["type"]:
        pool = [m for m in pool if m.case_type == daily.flag_type(case["evidence"])]
    if v["rule"]:
        pool = [m for m in pool if m.rule_version == case["rule_version"]
                and m.emergency == case["emergency"]]
    return pool


def run_variant(calib, live, v):
    store = CaseStore()
    for c in calib:
        store.add(daily.confirmed(c, c["truth"], 1.0, "officer"))
    rows = []
    for c in live:
        if daily.skill_tier(c) is None:                       # a hard case
            used = retrieve(pool_for(store, c, v), daily.features(c["evidence"]),
                            c["facility"], c["district"], c["date"], min_score=v["min_score"])
            answer = used[0][1].true_cause if used else None
            rows.append({"case_id": c["id"], "truth": c["truth"], "answer": answer,
                         "rule_version": c["rule_version"], "emergency": c["emergency"] or ""})
        store.add(daily.confirmed(c, c["truth"], 1.0, "officer"))
    return rows


def main(data_dir="data/synthetic", out_dir="experiments/results"):
    data = load(data_dir)
    rules = load_rules(Path(data_dir) / "rules.csv")
    calib = daily.build_cases(data, rules, *CALIB)
    live = daily.build_cases(data, rules, *LIVE)
    print(f"{'variant':<15} {'answered':>8} {'right':>6} {'wrong':>6} {'accuracy':>9} {'refused':>8}")
    results = {}
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    for name, v in VARIANTS.items():
        rows = run_variant(calib, live, v)
        answered = [r for r in rows if r["answer"]]
        right = sum(r["answer"] == r["truth"] for r in answered)
        acc = 100 * right / len(answered) if answered else 0
        print(f"{name:<15} {len(answered):>8} {right:>6} {len(answered) - right:>6} {acc:>8.1f}% "
              f"{len(rows) - len(answered):>8}")
        results[name] = rows
        with open(out / f"memory_ablation_{name}.csv", "w", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    return results


if __name__ == "__main__":
    main()
