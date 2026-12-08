"""Emergency mode on tiny data: E1 flood in Pishin on days 10-14 only."""
from datetime import date, timedelta

from guardmind.pipeline import emergency
from guardmind.pipeline.evidence import DISEASES, Data
from guardmind.rules.registry import load_rules

D0 = date(2026, 6, 1)
FACS = {"F001": {"facility_id": "F001", "name": "Quetta A", "district": "Quetta", "neighbours": "F007", "private": "no"},
        "F007": {"facility_id": "F007", "name": "Pishin A", "district": "Pishin", "neighbours": "F001", "private": "no"}}


def rules(tmp_path):
    p = tmp_path / "rules.csv"
    p.write_text("version,valid_from,valid_to,emergency,emergency_type,area,change\n"
                 "R2,2026-01-01,,no,,all,alert at 2.5x the average\n"
                 "E1,2026-06-10,2026-06-14,yes,flood,Pishin,flood emergency in Pishin\n")
    return load_rules(p)


def make_data(missing=()):
    counts, reported = {}, {}
    for k in range(20):
        day = D0 + timedelta(k)
        for f in FACS:
            if (k, f) in missing:
                continue
            reported[(day, f)] = f"{day} 15:00"
            for x in DISEASES:
                counts[(day, f, x)] = 5
    return Data(counts, reported, FACS, [])


def alert(k, fac, answer):
    day = D0 + timedelta(k)
    return {"date": day.isoformat(), "date_obj": day, "facility_id": fac, "answer": answer,
            "en": f"{answer} at {fac}", "ur": "..."}


def test_emergency_only_in_its_district_and_dates(tmp_path):
    r = rules(tmp_path)
    assert emergency.emergency_for(r, D0 + timedelta(11), "Pishin").version == "E1"
    assert emergency.emergency_for(r, D0 + timedelta(11), "Quetta") is None
    assert emergency.emergency_for(r, D0 + timedelta(16), "Pishin") is None


def test_triage_groups_expected_and_puts_health_first(tmp_path):
    alerts = [alert(11, "F007", "missing_report"), alert(11, "F007", "late_report"),
              alert(11, "F007", "outbreak"), alert(11, "F001", "missing_report")]
    t = emergency.triage(alerts, rules(tmp_path), FACS, (D0 + timedelta(11)).isoformat())
    assert [a["answer"] for a in t["urgent"]] == ["outbreak"]
    assert len(t["expected"][("Pishin", "E1", "flood")]) == 2
    assert [a["facility_id"] for a in t["routine"]] == ["F001"]       # Quetta is not in the emergency


def test_no_change_outside_the_emergency(tmp_path):
    day = D0 + timedelta(5)
    t = emergency.triage([alert(5, "F007", "missing_report")], rules(tmp_path), FACS, day.isoformat())
    assert t["expected"] == {} and len(t["routine"]) == 1
    assert emergency.emergency_report([], make_data(), rules(tmp_path), day) is None


def test_silent_facility_after_two_missing_days(tmp_path):
    data = make_data(missing={(11, "F007"), (12, "F007")})
    r = rules(tmp_path)
    assert emergency.silent_facilities(data, r, D0 + timedelta(11)) == []           # only 1 day yet
    s = emergency.silent_facilities(data, r, D0 + timedelta(12))
    assert [(x["facility_id"], x["days_without_report"]) for x in s] == [("F007", 2)]
    assert emergency.silent_facilities(data, r, D0 + timedelta(13)) == []           # reported again


def test_report_has_all_sections(tmp_path):
    data = make_data(missing={(11, "F007"), (12, "F007")})
    alerts = [alert(12, "F007", "missing_report"), alert(12, "F001", "typing_error")]
    text = emergency.emergency_report(alerts, data, rules(tmp_path), D0 + timedelta(12))
    assert "EMERGENCY MODE" in text and "flood emergency in Pishin" in text
    assert "Pishin A (Pishin): no report for 2 days" in text
    assert "1 missing and 0 late" in text and "## Other districts (1)" in text
