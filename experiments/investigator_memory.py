"""Investigator on synthetic data v2: Runs 1-3 on the same test set.

Test set: every outbreak, typing error and ghost-data case from 1 April on,
plus the no_problem look-alikes and natural spikes, plus 15 normal days.
Private facilities are left out (their cases never go to an LLM).

Settings:
  evidence  Run 1: numbers only
  guide     Run 2: + what each cause looks like
  memory    Run 3: + guide + up to 3 confirmed past cases from the case store
  nearest   Baseline, no LLM: copy the confirmed cause of the best-matching past case

Memory works like the real system: cases are handled in date order, and after
each case the officer's confirmed answer goes into the case store. A case can only
use memory from earlier dates that passes the hard filters (role, confirmed,
flag type, rule version, emergency mode) and the minimum-match rule.

Run:  python experiments/investigator_memory.py --setting memory --model qwen2.5-7b
"""
import argparse
import csv
import json
import random
import sys
import time
from collections import defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from guardmind.agents.investigator import Investigator          # noqa: E402
from guardmind.agents.llm import ollama_llm                     # noqa: E402
from guardmind.escalation.calibration import ece                # noqa: E402
from guardmind.memory.case_store import Case, CaseStore         # noqa: E402
from guardmind.memory.retrieval import retrieve                 # noqa: E402
from guardmind.rules.registry import load_rules, rules_for      # noqa: E402
from investigator_live import DATA, DISEASES, GUIDE, evidence, load   # noqa: E402

CAUSES = ["outbreak", "typing_error", "ghost_data", "no_problem"]
TEST_FROM = date(2026, 4, 1)
N_NORMAL_DAYS = 15


def features(ev: dict) -> dict:
    """Flat numbers used to compare cases (retrieval needs flat numeric evidence)."""
    ratios = {x: (v["ratio"] or 0) for x, v in ev["diseases"].items()}
    main = max(ratios, key=ratios.get) if ev["flagged_disease"] == "ALL" else ev["flagged_disease"]
    return {
        "ratio": ratios[main],
        "count": ev["diseases"][main]["count"] or 0,
        "neighbours_raised": int(ev["diseases"][main]["neighbours_raised"].split()[0]),
        "other_max_ratio": max(r for x, r in ratios.items() if x != main),
        "same_as_days_back": ev["all_counts_same_as_days_back"] or 0,
    }


def flag_type(ev: dict) -> str:
    """What the flagger would have raised: a copied day or a count spike."""
    return "copied_day" if ev["all_counts_same_as_days_back"] else "spike"


def build_cases(seed=0):
    counts, neighbours, labels = load()
    facs = {r["facility_id"]: r for r in csv.DictReader(open(DATA / "facilities.csv", encoding="utf-8"))}
    rules = load_rules(DATA / "rules.csv")
    cases = []
    for lab in labels:
        if lab["problem"] in CAUSES:
            cases.append((lab["case_id"], date.fromisoformat(lab["date"]), lab["facility_id"],
                          lab["disease"], lab["problem"]))
    labelled = {(l["date"], l["facility_id"]) for l in labels}
    normal = sorted({(d, f) for (d, f, _) in counts
                     if d >= date(2026, 1, 15) and (d.isoformat(), f) not in labelled})
    rng = random.Random(seed)
    for i, (d, f) in enumerate(rng.sample(normal, N_NORMAL_DAYS), 1):
        cases.append((f"N{i:02d}", d, f, rng.choice(DISEASES), "no_problem"))
    out = []
    for cid, d, f, dis, truth in sorted(cases, key=lambda c: (c[1], c[0])):
        ev = evidence(counts, neighbours, d, f, dis)
        active = rules_for(rules, d, facs[f]["district"])
        out.append({"id": cid, "date": d, "facility": f, "district": facs[f]["district"],
                    "private": facs[f]["private"] == "yes", "truth": truth, "evidence": ev,
                    "rule_version": active.base.version,
                    "emergency": active.emergency.version if active.emergency else None})
    return out


def to_case(c, answer, confidence, tier):
    return Case(case_id=c["id"], case_type=flag_type(c["evidence"]), facility_id=c["facility"],
                district=c["district"], data_date=c["date"], rule_version=c["rule_version"],
                emergency=c["emergency"], evidence=features(c["evidence"]), answer=answer,
                confidence=confidence, tier=tier, true_cause=c["truth"], confirmed_by="officer")


def run(llm, setting, out_path):
    cases = build_cases()
    full_evidence = {c["id"]: c["evidence"] for c in cases}
    inv = Investigator(llm, allowed=CAUSES, guide="" if setting == "evidence" else GUIDE)
    store = CaseStore()
    rows = []
    for c in cases:
        is_test = c["date"] >= TEST_FROM and not c["private"]
        if not is_test:
            store.add(to_case(c, c["truth"], 1.0, "officer"))     # past case confirmed by an officer
            continue
        examples, used = [], []
        if setting in ("memory", "nearest"):
            pool = [m for m in store.eligible("investigator", flag_type(c["evidence"]),
                                              c["rule_version"], c["emergency"])
                    if m.data_date < c["date"]]
            used = retrieve(pool, features(c["evidence"]), c["facility"], c["district"], c["date"])
            examples = [(full_evidence[m.case_id], m.true_cause) for _, m in used]
        start = time.time()
        if setting == "nearest":
            answer, conf = (used[0][1].true_cause, round(used[0][0], 3)) if used else (None, None)
        else:
            result = inv.ask({"evidence": c["evidence"], "examples": examples})
            answer, conf = result if result else (None, None)
        correct = answer == c["truth"]
        for _, m in used:                                        # update track records
            m.times_retrieved += 1
            m.times_helped += int(correct)
        store.add(to_case(c, answer or "none", conf or 0.0, "small_llm"))   # officer confirms
        rows.append({"case_id": c["id"], "date": c["date"].isoformat(), "facility_id": c["facility"],
                     "truth": c["truth"], "answer": answer, "confidence": conf, "correct": correct,
                     "examples": len(examples),
                     "example_causes": ";".join(m.true_cause for _, m in used),
                     "rule_version": c["rule_version"], "emergency": c["emergency"] or "",
                     "seconds": round(time.time() - start, 1),
                     "reason": (inv.last_reply or {}).get("reason", "") if setting != "nearest" else ""})
        print(f"{c['id']:>5} {c['date']}  truth={c['truth']:<13} answer={str(answer):<13} "
              f"conf={conf}  examples={len(examples)}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    print(f"\n=== Summary: {setting} ===")
    by_type = defaultdict(list)
    for r in rows:
        by_type[r["truth"]].append(r["correct"])
    for t in CAUSES:
        ok = by_type[t]
        print(f"{t:<13} {sum(ok)}/{len(ok)} correct")
    total = sum(r["correct"] for r in rows)
    print(f"{'overall':<13} {total}/{len(rows)} correct ({100 * total / len(rows):.1f}%)")
    print(f"invalid replies (would escalate): {sum(r['answer'] is None for r in rows)}")
    answered = [r for r in rows if r["answer"] is not None]
    if answered:
        print(f"ECE of raw confidence: {ece([r['confidence'] for r in answered], [r['correct'] for r in answered]):.3f}")
    if setting in ("memory", "nearest"):
        with_ex = [r for r in rows if r["examples"]]
        print(f"cases given memory examples: {len(with_ex)}/{len(rows)}")
        if with_ex:
            print(f"  correct with examples: {sum(r['correct'] for r in with_ex)}/{len(with_ex)}")
            without = [r for r in rows if not r["examples"]]
            print(f"  correct without examples: {sum(r['correct'] for r in without)}/{len(without)}")
    print(f"saved: {out_path}")
    return rows


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen2.5-7b")
    ap.add_argument("--setting", choices=["evidence", "guide", "memory", "nearest"], required=True)
    args = ap.parse_args()
    run(ollama_llm(args.model), args.setting,
        Path(f"experiments/results/v2_{args.setting}_{args.model}.csv"))
