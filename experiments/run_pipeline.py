"""Run the daily pipeline on synthetic data v2.

Calibration period: 15 Jan - 31 Mar. Live period: 1 Apr - 30 Jun.
Run:  python experiments/run_pipeline.py --small qwen2.5-7b --large qwen2.5-14b
      python experiments/run_pipeline.py --small none --large none   (code and memory only, in seconds)
"""
import argparse
import csv
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from guardmind.agents.llm import ollama_llm                       # noqa: E402
from guardmind.escalation.router import Router                     # noqa: E402
from guardmind.memory.case_store import CaseStore                  # noqa: E402
from guardmind.pipeline import daily                               # noqa: E402
from guardmind.pipeline.evidence import load                       # noqa: E402
from guardmind.rules.registry import load_rules                    # noqa: E402

CALIB = (date(2026, 1, 15), date(2026, 3, 31))
LIVE = (date(2026, 4, 1), date(2026, 6, 30))


def main(small, large, threshold, budget, audit, data_dir="data/synthetic", llm_factory=ollama_llm,
         out_dir="experiments/results"):
    data = load(data_dir)
    rules = load_rules(Path(data_dir) / "rules.csv")
    calib_cases = daily.build_cases(data, rules, *CALIB)
    live_cases = daily.build_cases(data, rules, *LIVE)
    full_evidence = {c["id"]: c["evidence"] for c in calib_cases + live_cases}

    store = CaseStore()
    memory = daily.MemoryTier(store)
    tiers = {"memory": memory}
    if small != "none":
        tiers["small_llm"] = daily.LLMTier(llm_factory(small), memory, full_evidence)
    if large != "none":
        tiers["large_llm"] = daily.LLMTier(llm_factory(large), memory, full_evidence)

    print(f"calibration cases: {len(calib_cases)}, live cases: {len(live_cases)}")
    scalers = daily.calibrate(calib_cases, tiers, store)
    ladder = [("skill", daily.skill_tier)] + [(n, daily.Calibrated(t, scalers[n])) for n, t in tiers.items()]
    router = Router(ladder, threshold=threshold, large_llm_budget=budget, audit_rate=audit)
    rows = daily.run_live(live_cases, router, store)

    text = daily.summary(rows)
    print("\n=== Pipeline results (live period) ===")
    print(f"models: small={small} large={large}  threshold={threshold}  audit={audit}")
    print(text)
    name = f"pipeline_{small}_{large}_t{threshold}"
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    with open(out / f"{name}.csv", "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    (out / f"{name}.txt").write_text(f"models: small={small} large={large} threshold={threshold} audit={audit}\n{text}\n")
    print(f"saved: {out / name}.csv")
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--small", default="qwen2.5-7b")
    ap.add_argument("--large", default="qwen2.5-14b")
    ap.add_argument("--threshold", type=float, default=0.95, help="calibrated confidence needed to accept")
    ap.add_argument("--budget", type=int, default=50, help="large-model calls per day")
    ap.add_argument("--audit", type=float, default=0.05, help="share of automatic answers checked by an officer")
    a = ap.parse_args()
    main(a.small, a.large, a.threshold, a.budget, a.audit)
