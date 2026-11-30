from datetime import date

import pytest

from guardmind.memory.case_store import Case
from guardmind.memory.retrieval import place, recency, relevance, retrieve, track_record

DAY = date(2026, 3, 10)
QUERY = {"count": 0, "neighbours_avg": 11}


def make_case(**changes):
    values = dict(
        case_id="C1", case_type="late_report", facility_id="F001", district="Quetta",
        data_date=DAY, rule_version="R1", emergency=None, evidence=dict(QUERY),
        answer="late_report", confidence=0.8, tier="small_llm",
        true_cause="late_report", confirmed_by="DHO Quetta",
    )
    values.update(changes)
    return Case(**values)


def test_relevance():
    assert relevance(QUERY, QUERY) == 1.0                   # identical evidence
    assert relevance({"count": 0}, {"count": 10}) == 0.0    # completely different
    assert relevance({"count": 0}, {"other": 5}) == 0.0     # nothing to compare


def test_place():
    assert place("F001", "Quetta", make_case()) == 1.0
    assert place("F002", "Quetta", make_case()) == 0.7
    assert place("F009", "Pishin", make_case()) == 0.4


def test_recency():
    assert recency(DAY, make_case()) == 1.0
    assert recency(date(2026, 7, 28), make_case()) == pytest.approx(0.5, abs=0.01)   # 140 days later


def test_track_record():
    assert track_record(make_case()) == 0.5                                  # new case: neutral
    assert track_record(make_case(times_retrieved=3, times_helped=3)) == 0.8


GOOD = make_case(case_id="good")                                             # score 0.875
WEAK = make_case(case_id="weak", facility_id="F009", district="Pishin",
                 evidence={"count": 20, "neighbours_avg": 2})                # score ~0.50


def test_best_case_comes_first():
    found = retrieve([WEAK, GOOD], QUERY, "F001", "Quetta", DAY)
    assert [c.case_id for _, c in found] == ["good", "weak"]
    assert found[0][0] == pytest.approx(0.875)


def test_weak_memory_is_never_shown():
    assert retrieve([WEAK], QUERY, "F001", "Quetta", DAY) == []


def test_top_k_limits_results():
    many = [make_case(case_id=f"C{i}") for i in range(5)]
    assert len(retrieve(many, QUERY, "F001", "Quetta", DAY, top_k=3)) == 3


def test_no_cases_gives_nothing():
    assert retrieve([], QUERY, "F001", "Quetta", DAY) == []
