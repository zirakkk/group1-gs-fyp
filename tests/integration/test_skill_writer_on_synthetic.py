"""The skill tester decides: a safe proposed rule goes to shadow, a loose one is retired."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments"))

import skill_writer_run  # noqa: E402

RULES = {
    "typing_error": [{"field": "extra_zero", "op": "==", "value": 1}, {"field": "ratio", "op": ">=", "value": 4}],
    "outbreak": [{"field": "ratio", "op": ">=", "value": 1}],
    "ghost_data": [{"field": "same_as_days_back", "op": ">=", "value": 1}, {"field": "copy_chance", "op": "<=", "value": 0.004}],
    "no_problem": None,
}


def fake_llm(prompt):
    target = prompt.split('true for the "')[1].split('"')[0]
    rule = RULES[target]
    return "no idea" if rule is None else json.dumps({"conditions": rule, "reason": "fake"})


def test_gate_keeps_safe_rule_and_retires_loose_ones():
    results = {r["target"]: r for r in skill_writer_run.main("fake", llm=fake_llm)}
    assert results["typing_error"]["state"] == "shadow"
    assert results["outbreak"]["state"] == "retired"      # many false alarms
    assert results["ghost_data"]["state"] == "retired"    # some false alarms
    assert results["no_problem"]["state"] == "-"          # no valid rule
