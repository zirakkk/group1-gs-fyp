"""evaluate.py on a tiny answer key, so every number can be checked by hand."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments"))

import evaluate  # noqa: E402

LABELS = [
    {"case_id": "C1", "date": "2026-02-01", "facility_id": "F001", "disease": "ALL",
     "problem": "missing_report", "details": ""},
    {"case_id": "C2", "date": "2026-02-03", "facility_id": "F002", "disease": "Malaria", "problem": "outbreak",
     "details": "Malaria x3.0 of normal for 3 days (2026-02-03 to 2026-02-05); also raised at F003 (x2.1) on the same days"},
    {"case_id": "C3", "date": "2026-02-04", "facility_id": "F004", "disease": "Measles",
     "problem": "typing_error", "details": ""},
    {"case_id": "C4", "date": "2026-02-06", "facility_id": "F005", "disease": "ALL",
     "problem": "no_problem", "details": "look-alike"},
]


def ans(day, fac, answer, disease="ALL"):
    return {"date": date(2026, 2, day), "facility_id": fac, "disease": disease, "answer": answer}


def test_outbreak_covers_its_whole_episode_and_neighbours():
    cells = evaluate.label_cells(LABELS[1])
    assert len(cells) == 6                      # 3 days x (F002 + neighbour F003)
    assert (date(2026, 2, 5), "F003", "Malaria") in cells


def test_perfect_answers():
    r = evaluate.score([ans(1, "F001", "missing_report"), ans(4, "F003", "outbreak", "Malaria"),
                        ans(4, "F004", "typing_error", "Measles")], LABELS)["per_problem"]
    for p in ("missing_report", "outbreak", "typing_error"):
        assert r[p]["caught"] == 1 and r[p]["missed"] == 0 and r[p]["false_alarms"] == 0
        assert r[p]["precision"] == 1.0 and r[p]["recall"] == 1.0 and r[p]["f1"] == 1.0


def test_answer_on_a_clean_day_is_a_false_alarm():
    r = evaluate.score([ans(6, "F005", "ghost_data"), ans(9, "F009", "outbreak", "Measles")], LABELS)
    assert r["per_problem"]["ghost_data"]["false_alarms"] == 1
    assert r["per_problem"]["outbreak"]["false_alarms"] == 1
    assert r["per_problem"]["outbreak"]["missed"] == 1
    assert r["confusion"]["no_problem"]["ghost_data"] == 1


def test_wrong_cause_counts_as_missed_and_false_alarm():
    r = evaluate.score([ans(4, "F004", "outbreak", "Measles")], LABELS)
    assert r["per_problem"]["typing_error"]["missed"] == 1
    assert r["per_problem"]["outbreak"]["false_alarms"] == 1
    assert r["confusion"]["typing_error"]["outbreak"] == 1


def test_two_answers_on_one_outbreak_catch_it_once():
    r = evaluate.score([ans(3, "F002", "outbreak", "Malaria"), ans(4, "F002", "outbreak", "Malaria")], LABELS)
    o = r["per_problem"]["outbreak"]
    assert o["caught"] == 1 and o["false_alarms"] == 0 and o["precision"] == 1.0


def test_period_filter():
    r = evaluate.score([], LABELS, first=date(2026, 2, 2))
    assert r["per_problem"]["missing_report"]["planted"] == 0
    assert r["per_problem"]["typing_error"]["planted"] == 1


def test_reads_pipeline_csv_and_skips_officer(tmp_path):
    p = tmp_path / "pipeline.csv"
    p.write_text("case_id,date,facility_id,tier,answer\n"
                 "X1,2026-02-01,F001,skill,missing_report\nX2,2026-02-04,F004,officer,typing_error\n")
    assert len(evaluate.read_answers(p)) == 2
    auto = evaluate.read_answers(p, auto_only=True)
    assert len(auto) == 1 and auto[0]["disease"] == "ALL"
