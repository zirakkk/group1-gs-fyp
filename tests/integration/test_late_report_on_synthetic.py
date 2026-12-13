from guardmind.skills import late_report, tester


def test_late_report_skill_matches_answer_key():
    flagged = late_report.scan("data/synthetic/daily_counts.csv")
    truth = tester.load_answer_key("data/synthetic/labels.csv", "late_report")
    result = tester.compare(flagged, truth)
    assert result["passed"], result
    assert result["caught"] == len(truth)


from guardmind.skills.skill_store import Skill, SkillStore


def test_real_late_report_skill_reaches_shadow():
    store = SkillStore()
    skill = Skill(skill_id=late_report.SKILL_ID, case_type=late_report.CASE_TYPE,
                  rule_version="R2", emergency=None,
                  source_case_ids=["C007", "C010", "C017"])
    flagged = late_report.scan("data/synthetic/daily_counts.csv")
    truth = tester.load_answer_key("data/synthetic/labels.csv", "late_report")
    tester.gate(store, skill, flagged, truth)
    assert skill.state == "shadow"
