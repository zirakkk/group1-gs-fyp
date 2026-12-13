from datetime import date

import pytest

from guardmind.rules.registry import load_rules, rules_for

RULES = load_rules("data/synthetic/rules.csv")


def test_march_quetta_uses_r1():
    active = rules_for(RULES, date(2026, 3, 15), "Quetta")
    assert active.base.version == "R1"
    assert active.emergency is None


def test_april_quetta_uses_r2():
    active = rules_for(RULES, date(2026, 4, 10), "Quetta")
    assert active.base.version == "R2"
    assert active.emergency is None


def test_flood_in_pishin_adds_emergency_on_top_of_r2():
    active = rules_for(RULES, date(2026, 6, 5), "Pishin")
    assert active.base.version == "R2"
    assert active.emergency.version == "E1"
    assert active.emergency.emergency_type == "flood"


def test_flood_does_not_apply_to_quetta():
    active = rules_for(RULES, date(2026, 6, 5), "Quetta")
    assert active.emergency is None


def test_flood_ends_after_15_june():
    active = rules_for(RULES, date(2026, 6, 16), "Pishin")
    assert active.emergency is None


def test_boundary_days():
    assert rules_for(RULES, date(2026, 3, 31), "Quetta").base.version == "R1"
    assert rules_for(RULES, date(2026, 4, 1), "Quetta").base.version == "R2"


def test_date_with_no_rule_raises_error():
    with pytest.raises(ValueError):
        rules_for(RULES, date(2025, 12, 31), "Quetta")
