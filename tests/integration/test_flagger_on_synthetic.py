"""On the synthetic data the flagger must find every missing, late and copied (ghost) day."""
from guardmind.pipeline import evidence as ev, flagger
from guardmind.rules.registry import load_rules


def test_flagger_catches_exact_problems():
    data = ev.load("data/synthetic")
    rules = load_rules("data/synthetic/rules.csv")
    cases = flagger.to_cases(flagger.run(data, rules), data, rules)
    found = {(c["date"].isoformat(), c["facility"]) for c in cases}
    for lab in data.labels:
        if lab["problem"] in ("missing_report", "late_report", "ghost_data") and lab["date"] >= "2026-01-15":
            assert (lab["date"], lab["facility_id"]) in found, lab["case_id"]
    assert sum(c["truth"] == "outbreak" for c in cases) > 0
