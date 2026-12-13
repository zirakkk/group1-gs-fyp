"""Flagger tests on tiny hand-made data, so each flag can be checked exactly."""
from datetime import date, timedelta

from guardmind.pipeline import flagger
from guardmind.pipeline.evidence import DISEASES, Data
from guardmind.rules.registry import load_rules

D0 = date(2026, 1, 1)
FACS = {"F001": {"facility_id": "F001", "district": "Quetta", "neighbours": "F002", "private": "no"},
        "F002": {"facility_id": "F002", "district": "Quetta", "neighbours": "F001", "private": "no"}}


def make_data(days=20, change=None, missing=(), late=()):
    """Two facilities with steady counts. Diarrhoea repeats only every 8 days, so no normal day
    looks copied from the 7 days before it."""
    counts, reported = {}, {}
    for k in range(days):
        day = D0 + timedelta(k)
        for f in FACS:
            if (k, f) in missing:
                continue
            reported[(day, f)] = f"{day + timedelta(1 if (k, f) in late else 0)} 15:00"
            for i, x in enumerate(DISEASES):
                counts[(day, f, x)] = [10 + k % 8, 5 + k % 2, 2][i]
    for (k, f, x), value in (change or {}).items():
        counts[(D0 + timedelta(k), f, x)] = value
    return Data(counts, reported, FACS, [])


def rules(tmp_path):
    p = tmp_path / "rules.csv"
    p.write_text("version,valid_from,valid_to,emergency,emergency_type,area,change\n"
                 "R1,2026-01-01,2026-01-17,no,,all,alert when a count is at least 2.0x its average\n"
                 "R2,2026-01-18,,no,,all,threshold raised from 2.0x to 2.5x the average\n")
    return load_rules(p)


def kinds(flags, k, fac="F001"):
    return sorted(f["flag"] for f in flags if f["date"] == D0 + timedelta(k) and f["facility_id"] == fac)


def test_threshold_is_read_from_each_rule_version(tmp_path):
    r = rules(tmp_path)
    assert flagger.spike_threshold(r, D0 + timedelta(16), "Quetta") == 2.0
    assert flagger.spike_threshold(r, D0 + timedelta(18), "Quetta") == 2.5   # "from 2.0x to 2.5x"


def test_normal_days_raise_no_flags(tmp_path):
    assert flagger.run(make_data(), rules(tmp_path)) == []


def test_first_14_days_are_skipped(tmp_path):
    flags = flagger.run(make_data(missing={(3, "F001")}), rules(tmp_path))
    assert flags == []


def test_missing_and_late(tmp_path):
    flags = flagger.run(make_data(missing={(15, "F001")}, late={(16, "F002")}), rules(tmp_path))
    assert kinds(flags, 15) == ["missing_report"]
    assert kinds(flags, 16, "F002") == ["late_report"]


def test_spike_needs_two_days_in_a_row(tmp_path):
    one_day = {(15, "F001", "Malaria"): 15}
    two_days = {(15, "F001", "Malaria"): 15, (16, "F001", "Malaria"): 15}
    assert flagger.run(make_data(change=one_day), rules(tmp_path)) == []
    assert kinds(flagger.run(make_data(change=two_days), rules(tmp_path)), 16) == ["spike"]


def test_higher_threshold_under_r2(tmp_path):
    # Malaria normal is about 5.5; 13 is about 2.2x: a spike under R1 (2.0x), not under R2 (2.5x)
    r1 = {(15, "F001", "Malaria"): 13, (16, "F001", "Malaria"): 13}
    r2 = {(18, "F001", "Malaria"): 13, (19, "F001", "Malaria"): 13}
    assert kinds(flagger.run(make_data(change=r1), rules(tmp_path)), 16) == ["spike"]
    assert flagger.run(make_data(change=r2), rules(tmp_path)) == []


def test_extreme_value(tmp_path):
    flags = flagger.run(make_data(change={(15, "F001", "Diarrhoea"): 150}), rules(tmp_path))
    assert kinds(flags, 15) == ["extreme_value"]


def test_copied_day(tmp_path):
    data = make_data()
    for x in DISEASES:                       # day 15 = exact copy of day 13
        data.counts[(D0 + timedelta(15), "F001", x)] = data.counts[(D0 + timedelta(13), "F001", x)]
    assert kinds(flagger.run(data, rules(tmp_path)), 15) == ["copied_day"]


def test_to_cases_has_pipeline_keys(tmp_path):
    r = rules(tmp_path)
    data = make_data(missing={(15, "F001")})
    cases = flagger.to_cases(flagger.run(data, r), data, r)
    assert len(cases) == 1
    assert set(cases[0]) == {"id", "date", "facility", "district", "private", "truth", "evidence",
                             "reported_at", "rule_version", "emergency"}
    assert cases[0]["truth"] == "no_problem" and cases[0]["rule_version"] == "R1"
