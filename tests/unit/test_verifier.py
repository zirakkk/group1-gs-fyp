"""The verifier must catch every kind of wrong number, and pass a correct case."""
import copy
from datetime import date, timedelta

from guardmind.pipeline import evidence as ev, verifier
from guardmind.pipeline.evidence import DISEASES, Data

D0 = date(2026, 1, 1)
FACS = {"F001": {"facility_id": "F001", "district": "Quetta", "neighbours": "F002", "private": "no"},
        "F002": {"facility_id": "F002", "district": "Quetta", "neighbours": "F001", "private": "yes"}}


def make_data(days=20):
    counts, reported = {}, {}
    for k in range(days):
        day = D0 + timedelta(k)
        for f in FACS:
            reported[(day, f)] = f"{day} 15:00"
            for i, x in enumerate(DISEASES):
                counts[(day, f, x)] = [10 + k % 8, 5 + k % 2, 2][i]
    for x in DISEASES:                                   # day 16 at F001 copies day 14
        counts[(D0 + timedelta(16), "F001", x)] = counts[(D0 + timedelta(14), "F001", x)]
    return Data(counts, reported, FACS, [])


DATA = make_data()
DAY = D0 + timedelta(16)


def good_case(flagged="Diarrhoea"):
    return {"id": "X1", "date": DAY, "facility": "F001", "district": "Quetta", "private": False,
            "evidence": ev.evidence(DATA, DAY, "F001", flagged), "reported_at": f"{DAY} 15:00"}


def fields(result):
    return [m["field"] for m in result["mismatches"]]


def test_correct_case_passes():
    assert verifier.verify(DATA, good_case()) == {"ok": True}
    assert verifier.verify(DATA, good_case("ALL")) == {"ok": True}


def test_wrong_count_is_caught():
    c = good_case(); c["evidence"]["diseases"]["Malaria"]["count"] += 1
    assert fields(verifier.verify(DATA, c)) == ["evidence.diseases.Malaria.count"]


def test_wrong_average_is_caught():
    c = good_case(); c["evidence"]["diseases"]["Diarrhoea"]["avg_14d"] += 2.0
    assert "evidence.diseases.Diarrhoea.avg_14d" in fields(verifier.verify(DATA, c))


def test_wrong_ratio_is_caught_but_rounding_is_allowed():
    c = good_case(); c["evidence"]["diseases"]["Measles"]["ratio"] += 0.005
    assert verifier.verify(DATA, c)["ok"]
    c["evidence"]["diseases"]["Measles"]["ratio"] += 0.5
    assert fields(verifier.verify(DATA, c)) == ["evidence.diseases.Measles.ratio"]


def test_wrong_copy_day_is_caught():
    c = good_case()
    assert c["evidence"]["all_counts_same_as_days_back"] == 2
    c["evidence"]["all_counts_same_as_days_back"] = 5
    assert fields(verifier.verify(DATA, c)) == ["evidence.all_counts_same_as_days_back"]


def test_hidden_copy_is_caught():
    c = good_case(); c["evidence"]["all_counts_same_as_days_back"] = None; c["evidence"]["copy_chance"] = None
    assert len(verifier.verify(DATA, c)["mismatches"]) == 2


def test_wrong_private_flag_is_caught():
    c = good_case(); c["facility"] = "F002"; c["private"] = False
    c["evidence"] = ev.evidence(DATA, DAY, "F002", "Diarrhoea")
    assert fields(verifier.verify(DATA, c)) == ["private"]


def test_missing_or_removed_numbers_are_caught():
    c = good_case(); del c["evidence"]["diseases"]["Malaria"]["ratio"]
    assert fields(verifier.verify(DATA, c)) == ["evidence.diseases.Malaria.ratio"]
    c = good_case(); c["evidence"] = None
    assert not verifier.verify(DATA, c)["ok"]


def test_unknown_facility_is_refused():
    c = good_case(); c["facility"] = "F999"
    assert not verifier.verify(DATA, c)["ok"]


def test_case_is_not_changed():
    c = good_case(); before = copy.deepcopy(c)
    verifier.verify(DATA, c)
    assert c == before
