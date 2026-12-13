import json

from guardmind.agents.skill_writer import SkillWriter, WrittenSkill, parse_rule

GOOD = json.dumps({"conditions": [{"field": "extra_zero", "op": "==", "value": 1},
                                  {"field": "ratio", "op": ">=", "value": 4}], "reason": "x"})


def evidence(ratio=10.0, extra_zero=True, missing=False):
    if missing:
        return {"flagged_disease": "Malaria", "missing": True}
    return {"flagged_disease": "Malaria", "missing": False, "extra_zero": extra_zero,
            "all_counts_same_as_days_back": None, "copy_chance": None,
            "diseases": {"Malaria": {"ratio": ratio, "yesterday_ratio": 1.0, "neighbours_raised": "0 of 3"},
                         "Measles": {"ratio": 1.0, "yesterday_ratio": 1.0, "neighbours_raised": "0 of 3"}}}


def test_good_rule_is_read():
    assert parse_rule(GOOD) == [{"field": "extra_zero", "op": "==", "value": 1.0},
                                {"field": "ratio", "op": ">=", "value": 4.0}]


def test_unknown_field_is_refused():
    assert parse_rule('{"conditions": [{"field": "patient_name", "op": "==", "value": 1}]}') is None


def test_unknown_operator_is_refused():
    assert parse_rule('{"conditions": [{"field": "ratio", "op": "!=", "value": 1}]}') is None


def test_code_or_prose_is_refused():
    assert parse_rule("import os; os.system('rm -rf /')") is None
    assert parse_rule("I would flag high ratios.") is None


def test_too_many_conditions_are_refused():
    many = [{"field": "ratio", "op": ">=", "value": i} for i in range(5)]
    assert parse_rule(json.dumps({"conditions": many})) is None


def test_written_skill_fires_only_when_all_conditions_hold():
    skill = WrittenSkill("W1", "typing_error", parse_rule(GOOD))
    assert skill.check(evidence())["answer"] == "typing_error"
    assert skill.check(evidence(ratio=2.0)) is None
    assert skill.check(evidence(extra_zero=False)) is None
    assert skill.check(evidence(missing=True)) is None


def test_writer_needs_three_confirmed_cases():
    calls = []
    writer = SkillWriter(lambda p: calls.append(p) or GOOD)
    assert writer.write("W1", "typing_error", [{}, {}], []) is None
    assert calls == []                                    # the LLM was not even asked
    assert writer.write("W1", "typing_error", [{}, {}, {}], []) is not None
