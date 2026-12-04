from datetime import date

import pytest

from guardmind.memory.case_store import Case, CaseStore


def make_case(**changes):
    values = dict(
        case_id="C1", case_type="late_report", facility_id="F001", district="Quetta",
        data_date=date(2026, 3, 2), rule_version="R1", emergency=None,
        evidence={"count": 0, "neighbours_avg": 11}, answer="late_report",
        confidence=0.8, tier="small_llm", true_cause="late_report", confirmed_by="DHO Quetta",
    )
    values.update(changes)
    return Case(**values)


def test_confirmed_case_is_stored():
    store = CaseStore()
    store.add(make_case())
    assert len(store.cases) == 1


def test_unconfirmed_case_is_refused():
    with pytest.raises(ValueError):
        CaseStore().add(make_case(true_cause=None))


def test_duplicate_case_is_refused():
    store = CaseStore()
    store.add(make_case())
    with pytest.raises(ValueError):
        store.add(make_case())


def test_was_correct():
    assert make_case().was_correct is True
    assert make_case(answer="outbreak").was_correct is False


def test_store_has_no_delete():
    assert not hasattr(CaseStore(), "delete")


def filled_store():
    store = CaseStore()
    store.add(make_case(case_id="match"))
    store.add(make_case(case_id="other_type", case_type="outbreak", answer="outbreak", true_cause="outbreak"))
    store.add(make_case(case_id="old_rules", rule_version="R2"))
    store.add(make_case(case_id="flood", emergency="E1"))
    store.add(make_case(case_id="private", allowed_roles=["officer"]))
    return store


def test_filters_keep_only_the_matching_case():
    found = filled_store().eligible("investigator", "late_report", "R1", None)
    assert [c.case_id for c in found] == ["match"]


def test_emergency_memory_used_only_in_that_emergency():
    found = filled_store().eligible("investigator", "late_report", "R1", "E1")
    assert [c.case_id for c in found] == ["flood"]


def test_role_filter_hides_private_cases():
    found = filled_store().eligible("officer", "late_report", "R1", None)
    assert [c.case_id for c in found] == ["private"]
