"""Skill life cycle in the daily run: test before shadow, shadow before active, one scope per rule version."""
from datetime import date

from guardmind.skills.lifecycle import MIN_CONFIRMED, SkillLifecycle

# one toy skill: fires when evidence says "x"
SKILLS = {"S-x": ("x_problem", True, lambda c: c["evidence"].get("x"), {})}


def case(i, x, rule="R1", emergency=None):
    return {"id": f"c{i}", "date": date(2026, 1, 1), "rule_version": rule, "emergency": emergency,
            "evidence": {"missing": False, "x": x}}


def test_draft_shadow_active_then_answers():
    lc = SkillLifecycle(SKILLS)
    for i in range(MIN_CONFIRMED):
        lc.observe(case(i, True), "x_problem")
    assert lc.store.skills["S-x@R1/normal"].state == "shadow"
    assert lc.tier(case(9, True)) is None                       # shadow skills do not answer
    for i in range(3, 6):
        lc.observe(case(i, True), "x_problem")
    assert lc.store.skills["S-x@R1/normal"].state == "active"
    assert lc.tier(case(10, True)) == ("x_problem", 1.0)


def test_false_alarm_in_test_retires_skill():
    lc = SkillLifecycle(SKILLS)
    lc.observe(case(0, True), "no_problem")                     # fires, but officer said no problem
    for i in range(1, 1 + MIN_CONFIRMED):
        lc.observe(case(i, True), "x_problem")
    assert lc.store.skills["S-x@R1/normal"].state == "retired"


def test_shadow_disagreement_retires_skill():
    lc = SkillLifecycle(SKILLS)
    for i in range(MIN_CONFIRMED):
        lc.observe(case(i, True), "x_problem")
    lc.observe(case(5, True), "no_problem")
    assert lc.store.skills["S-x@R1/normal"].state == "retired"


def test_new_rule_version_needs_new_test():
    lc = SkillLifecycle(SKILLS)
    for i in range(6):
        lc.observe(case(i, True), "x_problem")
    assert lc.tier(case(20, True)) == ("x_problem", 1.0)
    assert lc.tier(case(21, True, rule="R2")) is None           # R1 skill is not used under R2
    assert lc.tier(case(22, True, emergency="E1")) is None      # nor in an emergency


def test_missing_report_is_always_answered():
    lc = SkillLifecycle(SKILLS)
    c = {"id": "m", "rule_version": "R1", "emergency": None, "evidence": {"missing": True}}
    assert lc.tier(c) == ("missing_report", 1.0)
