"""The two pattern skills must never raise a false alarm, in either period."""
from datetime import date

from guardmind.pipeline.evidence import load
from guardmind.skills import ghost_data, tester, typing_error

PERIODS = [(date(2026, 1, 15), date(2026, 3, 31)), (date(2026, 4, 1), date(2026, 6, 30))]


def check_skill(skill):
    data = load("data/synthetic")
    for first, last in PERIODS:
        truth = {k for k in tester.load_answer_key("data/synthetic/labels.csv", skill.CASE_TYPE)
                 if first.isoformat() <= k[0] <= last.isoformat()}
        result = tester.compare(skill.scan(data, first, last), truth, allow_misses=True)
        assert result["passed"], result["false_alarms"]
        assert result["caught"] > 0


def test_typing_error_skill_has_no_false_alarms():
    check_skill(typing_error)


def test_ghost_data_skill_has_no_false_alarms():
    check_skill(ghost_data)
