"""Skill writer on synthetic data v2.

For each cause, the agent sees confirmed calibration-period cases (15 Jan - 31 Mar) that the
existing skills pass on, and proposes a rule. The skill tester then gates the rule on the
whole calibration period (at least one catch, zero false alarms): pass -> shadow, fail -> retired.
Shadow skills are then checked, without changing anything, on the live period (1 Apr - 30 Jun).

Run:  python experiments/skill_writer_run.py --model qwen2.5-7b
"""
import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from guardmind.agents.skill_writer import SkillWriter, skill_features   # noqa: E402
from guardmind.pipeline import daily                                     # noqa: E402
from guardmind.pipeline.evidence import load                             # noqa: E402
from guardmind.rules.registry import load_rules                          # noqa: E402
from guardmind.skills import tester                                      # noqa: E402
from guardmind.skills.skill_store import Skill, SkillStore               # noqa: E402
from run_pipeline import CALIB, LIVE, make_llm                            # noqa: E402

TARGETS = ["outbreak", "typing_error", "ghost_data", "no_problem"]


def score(skill, cases):
    """What the skill flags among cases, compared with their true causes."""
    flagged = {c["id"] for c in cases if skill.check(c["evidence"])}
    truth = {c["id"] for c in cases if c["truth"] == skill.CASE_TYPE}
    return tester.compare(flagged, truth, allow_misses=True)


def main(model, data_dir="data/synthetic", llm=None, seed=0):
    data = load(data_dir)
    rules = load_rules(Path(data_dir) / "rules.csv")
    calib = daily.build_cases(data, rules, *CALIB)
    live = daily.build_cases(data, rules, *LIVE)
    hard_calib = [c for c in calib if daily.skill_tier(c) is None]
    hard_live = [c for c in live if daily.skill_tier(c) is None]
    writer = SkillWriter(llm or make_llm(model))
    store = SkillStore()
    rng = random.Random(seed)
    results = []
    for i, target in enumerate(TARGETS, 1):
        pos = [c for c in hard_calib if c["truth"] == target]
        neg = [c for c in hard_calib if c["truth"] != target]
        rng.shuffle(neg)
        skill = writer.write(f"W{i:02d}-{target}", target,
                             [skill_features(c["evidence"]) for c in pos],
                             [(skill_features(c["evidence"]), c["truth"]) for c in neg])
        line = {"target": target, "examples": len(pos)}
        if skill is None:
            line.update(rule="(no valid rule proposed)", state="-")
            results.append(line)
            print(f"{target:<13} no valid rule proposed")
            continue
        record = Skill(skill_id=skill.SKILL_ID, case_type=target, rule_version="R1",
                       emergency=None, source_case_ids=[c["id"] for c in pos])
        gate = score(skill, hard_calib)
        passed = gate["passed"] and gate["caught"] > 0
        store.add(record)
        store.move(record.skill_id, "shadow" if passed else "retired")
        check = score(skill, hard_live)
        line.update(rule=skill.describe(), state=record.state,
                    calib=f"{gate['caught']}/{len(pos)} caught, {len(gate['false_alarms'])} false",
                    live=f"{check['caught']} caught, {len(check['false_alarms'])} false")
        results.append(line)
        print(f"{target:<13} {record.state:<8} rule: {skill.describe()}")
        print(f"{'':<13} calibration: {line['calib']} | live (check only): {line['live']}")
    return results


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen2.5-7b")
    main(ap.parse_args().model)
