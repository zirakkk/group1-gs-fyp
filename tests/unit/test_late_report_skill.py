from datetime import date

from guardmind.skills import late_report, tester

DAY = date(2026, 4, 10)


def test_same_day_is_not_late():
    assert late_report.check(DAY, "2026-04-10 23:59") is None


def test_next_day_is_one_day_late():
    verdict = late_report.check(DAY, "2026-04-11 00:01")
    assert verdict["answer"] == "late_report"
    assert verdict["days_late"] == 1
    assert verdict["confidence"] == 1.0


def test_two_days_late():
    assert late_report.check(DAY, "2026-04-12 09:00")["days_late"] == 2


def test_no_time_is_not_this_skills_job():
    assert late_report.check(DAY, "") is None


def test_tester_passes_exact_match():
    result = tester.compare({("d1", "F1")}, {("d1", "F1")})
    assert result["passed"] and result["caught"] == 1


def test_tester_fails_on_a_miss():
    result = tester.compare(set(), {("d1", "F1")})
    assert not result["passed"]
    assert result["missed"] == [("d1", "F1")]


def test_tester_fails_on_a_false_alarm():
    result = tester.compare({("d2", "F2")}, set())
    assert not result["passed"]
    assert result["false_alarms"] == [("d2", "F2")]


from guardmind.skills.skill_store import Skill, SkillStore


def make_skill():
    return Skill(skill_id="S-test", case_type="late_report",
                 rule_version="R2", emergency=None)


def test_gate_passing_skill_goes_to_shadow():
    store, skill = SkillStore(), make_skill()
    tester.gate(store, skill, {("d1", "F1")}, {("d1", "F1")})
    assert skill.state == "shadow"


def test_gate_failing_skill_is_retired():
    store, skill = SkillStore(), make_skill()
    tester.gate(store, skill, {("d2", "F2")}, {("d1", "F1")})
    assert skill.state == "retired"
