"""Checks that the synthetic data matches its answer key (labels.csv).

Independent of the generator: it reads only the CSV files.
"""
import csv
import re
from datetime import date, datetime, timedelta

import pytest

DATA = "data/synthetic"
DISEASES = ["Diarrhoea", "Malaria", "Measles"]


@pytest.fixture(scope="module")
def data():
    rows = list(csv.DictReader(open(f"{DATA}/daily_counts.csv")))
    labels = list(csv.DictReader(open(f"{DATA}/labels.csv")))
    facs = list(csv.DictReader(open(f"{DATA}/facilities.csv")))
    counts = {(date.fromisoformat(r["date"]), r["facility_id"], r["disease"]): int(r["count"]) for r in rows}
    reported = {(date.fromisoformat(r["date"]), r["facility_id"]): r["reported_at"] for r in rows}
    return rows, labels, facs, counts, reported


def labelled(labels, problem):
    return {(l["date"], l["facility_id"]) for l in labels if l["problem"] == problem}


def test_every_facility_day_has_three_rows_and_one_time(data):
    rows, *_ = data
    seen = {}
    for r in rows:
        seen.setdefault((r["date"], r["facility_id"]), set()).add((r["disease"], r["reported_at"]))
    assert all(len(v) == 3 and len({t for _, t in v}) == 1 for v in seen.values())


def test_nothing_planted_in_warm_up(data):
    _, labels, *_ = data
    assert all(l["date"] >= "2026-01-15" for l in labels if l["problem"] != "no_problem")


def test_late_reports_match_labels_exactly(data):
    _, labels, _, _, reported = data
    late = {(d.isoformat(), f) for (d, f), t in reported.items()
            if datetime.strptime(t, "%Y-%m-%d %H:%M").date() > d}
    assert late == labelled(labels, "late_report")


def test_missing_reports_match_labels_exactly(data):
    _, labels, facs, _, reported = data
    days = {d for d, _ in reported}
    missing = {(d.isoformat(), f["facility_id"]) for d in days for f in facs
               if (d, f["facility_id"]) not in reported}
    assert missing == labelled(labels, "missing_report")


def test_typing_errors_hold_the_recorded_value(data):
    _, labels, _, counts, _ = data
    for l in labels:
        if l["problem"] == "typing_error":
            recorded = int(re.search(r"recorded (\d+)", l["details"]).group(1))
            assert counts[(date.fromisoformat(l["date"]), l["facility_id"], l["disease"])] == recorded


def test_ghost_days_are_exact_copies(data):
    _, labels, _, counts, _ = data
    for l in labels:
        if l["problem"] == "ghost_data":
            d, f = date.fromisoformat(l["date"]), l["facility_id"]
            src = date.fromisoformat(re.search(r"copied from (\S+)", l["details"]).group(1))
            assert [counts[(d, f, x)] for x in DISEASES] == [counts[(src, f, x)] for x in DISEASES]


def test_no_unlabelled_copied_looking_day(data):
    _, labels, _, counts, reported = data
    any_label = {(l["date"], l["facility_id"]) for l in labels if l["disease"] == "ALL"}
    in_outbreak = set()
    for l in labels:
        if l["problem"] == "outbreak":
            a, b = re.search(r"\((\S+) to (\S+)\)", l["details"]).groups()
            d, b = date.fromisoformat(a), date.fromisoformat(b)
            for g in [l["facility_id"]] + re.findall(r"(F\d{3}) \(x", l["details"]):
                while d <= b:
                    in_outbreak.add((d, g))
                    d += timedelta(1)
                d = date.fromisoformat(a)
    for (d, f) in reported:
        if (d.isoformat(), f) in any_label or (d, f) in in_outbreak:
            continue
        today = [counts[(d, f, x)] for x in DISEASES]
        for k in range(1, 8):
            s = d - timedelta(k)
            assert not ((s, f) in reported and today == [counts[(s, f, x)] for x in DISEASES]), (d, f)


def test_enough_cases_of_each_type(data):
    _, labels, *_ = data
    for problem in ["outbreak", "typing_error", "ghost_data", "late_report", "missing_report"]:
        assert len(labelled(labels, problem)) >= 30, problem
