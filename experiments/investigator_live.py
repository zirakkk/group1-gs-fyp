"""Live test: the Investigator on a real local LLM, on synthetic data v1.

For every planted outbreak, typing error and ghost-data case, plus 8 normal
days, it builds the evidence (numbers only), asks the Investigator and checks
the answer against the answer key. Results go to experiments/results/.

Run:  python experiments/investigator_live.py --model qwen2.5-7b
"""
import argparse
import csv
import json
import random
import sys
import time
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from guardmind.agents.investigator import Investigator          # noqa: E402
from guardmind.agents.llm import ollama_llm                     # noqa: E402
from guardmind.escalation.calibration import ece                # noqa: E402

DATA = Path("data/synthetic")
PROBLEMS = ["outbreak", "typing_error", "ghost_data"]
ALLOWED = PROBLEMS + ["no_problem"]
DISEASES = ["Diarrhoea", "Malaria", "Measles"]

GUIDE = """- outbreak: one disease clearly above normal (ratio about 2 or more), usually with neighbouring facilities raised too.
- typing_error: one disease suddenly far above normal (ratio about 10, like an extra zero) at this facility only; neighbours normal.
- ghost_data: all counts exactly the same as an earlier day (all_counts_same_as_days_back is a number): copied, not real.
- no_problem: counts close to normal (ratios roughly between 0.5 and 2) and no copied day."""


def load():
    counts = {}
    with open(DATA / "daily_counts.csv", newline="", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            counts[(date.fromisoformat(r["date"]), r["facility_id"], r["disease"])] = int(r["count"])
    with open(DATA / "facilities.csv", newline="", encoding="utf-8") as f:
        neighbours = {r["facility_id"]: r["neighbours"].split(";") for r in csv.DictReader(f)}
    with open(DATA / "labels.csv", newline="", encoding="utf-8") as f:
        labels = list(csv.DictReader(f))
    return counts, neighbours, labels


def ratio_to_normal(counts, day, fac, disease):
    """Today's count, its 14-day average before today, and the ratio."""
    past = [counts[(day - timedelta(d), fac, disease)] for d in range(1, 15)
            if (day - timedelta(d), fac, disease) in counts]
    today = counts.get((day, fac, disease))
    if today is None or not past:
        return today, None, None
    avg = sum(past) / len(past)
    return today, round(avg, 1), round(today / max(avg, 0.5), 2)


def evidence(counts, neighbours, day, fac, flagged):
    diseases = {}
    for d in DISEASES:
        count, avg, ratio = ratio_to_normal(counts, day, fac, d)
        raised = sum(1 for n in neighbours[fac]
                     if (ratio_to_normal(counts, day, n, d)[2] or 0) >= 1.5)
        diseases[d] = {"count": count, "avg_14d": avg, "ratio": ratio,
                       "neighbours_raised": f"{raised} of {len(neighbours[fac])}"}
    same_as = None
    today = [counts.get((day, fac, d)) for d in DISEASES]
    for back in range(1, 8):
        if today == [counts.get((day - timedelta(back), fac, d)) for d in DISEASES]:
            same_as = back
            break
    return {"flagged_disease": flagged, "diseases": diseases,
            "all_counts_same_as_days_back": same_as}


def build_cases(counts, neighbours, labels, n_normal=8, seed=0):
    cases = []
    for lab in labels:
        if lab["problem"] in PROBLEMS:
            day = date.fromisoformat(lab["date"])
            cases.append({"id": lab["case_id"], "truth": lab["problem"],
                          "evidence": evidence(counts, neighbours, day,
                                               lab["facility_id"], lab["disease"])})
    labelled = {(l["date"], l["facility_id"]) for l in labels}
    normal_days = sorted({(d, f) for (d, f, _) in counts
                          if d >= date(2026, 1, 15) and (d.isoformat(), f) not in labelled})
    rng = random.Random(seed)
    for i, (d, f) in enumerate(rng.sample(normal_days, n_normal), 1):
        cases.append({"id": f"N{i:02d}", "truth": "no_problem",
                      "evidence": evidence(counts, neighbours, d, f, rng.choice(DISEASES))})
    return cases


def run(llm, out_path, guide=""):
    counts, neighbours, labels = load()
    cases = build_cases(counts, neighbours, labels)
    inv = Investigator(llm, allowed=ALLOWED, guide=guide)
    rows = []
    for c in cases:
        start = time.time()
        result = inv.ask({"evidence": c["evidence"]})
        answer, conf = result if result else (None, None)
        rows.append({"case_id": c["id"], "truth": c["truth"], "answer": answer,
                     "confidence": conf, "correct": answer == c["truth"],
                     "seconds": round(time.time() - start, 1),
                     "reason": inv.last_reply["reason"] if inv.last_reply else "",
                     "evidence": json.dumps(c["evidence"])})
        print(f"{c['id']:>4}  truth={c['truth']:<13} answer={str(answer):<13} conf={conf}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print("\n=== Summary ===")
    by_type = defaultdict(list)
    for r in rows:
        by_type[r["truth"]].append(r["correct"])
    for t, ok in by_type.items():
        print(f"{t:<13} {sum(ok)}/{len(ok)} correct")
    total = sum(r["correct"] for r in rows)
    print(f"{'overall':<13} {total}/{len(rows)} correct ({100 * total / len(rows):.1f}%)")
    invalid = sum(r["answer"] is None for r in rows)
    print(f"invalid replies (would escalate): {invalid}")
    answered = [r for r in rows if r["answer"] is not None]
    if answered:
        e = ece([r["confidence"] for r in answered], [r["correct"] for r in answered])
        print(f"ECE of raw confidence: {e:.3f}  (0 = honest)")
    print(f"saved: {out_path}")
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen2.5-7b")
    ap.add_argument("--guide", action="store_true", help="tell the model what each cause looks like")
    args = ap.parse_args()
    name = f"investigator_live_{args.model}" + ("_guide" if args.guide else "")
    run(ollama_llm(args.model), Path(f"experiments/results/{name}.csv"),
        guide=GUIDE if args.guide else "")
