"""Skill sharing on hand-made cases: a skill that raises a false alarm in the new place is retired."""
from datetime import date

from guardmind.skills import sharing

EV_COPY = {"flagged_disease": "ALL", "missing": False, "all_counts_same_as_days_back": 2,
           "copy_chance": 0.0001, "extra_zero": None,
           "diseases": {x: {"count": 3, "avg_14d": 3.0, "ratio": 1.0, "yesterday_ratio": 1.0,
                            "neighbours_raised": "0 of 2"} for x in ("Diarrhoea", "Malaria", "Measles")}}
EV_NORMAL = dict(EV_COPY, all_counts_same_as_days_back=None, copy_chance=None)


def case(day, fac, ev, reported_at=None):
    d = date(2026, 2, day)
    return {"id": f"{fac}-{day}", "date": d, "facility": fac, "rule_version": "R1", "evidence": ev,
            "reported_at": reported_at or f"{d} 15:00"}


def labels(tmp_path, rows):
    p = tmp_path / "labels.csv"
    p.write_text("case_id,date,facility_id,disease,problem,details,difficulty\n" +
                 "".join(f"C{i},{d},{f},ALL,{prob},,normal\n" for i, (d, f, prob) in enumerate(rows)))
    return p


def test_package_holds_skills_not_data(tmp_path):
    cases = [case(3, "F001", EV_COPY)]
    pkg = sharing.package("Home", cases, labels(tmp_path, [("2026-02-03", "F001", "ghost_data")]), None)
    assert {s["skill_id"] for s in pkg["skills"]} == set(sharing.SHAREABLE)
    assert "F001" not in str(pkg) and "2026-02-03" not in str(pkg)          # no facility or day leaves home


def test_skill_passing_at_home_can_fail_in_new_place(tmp_path):
    home = [case(3, "F001", EV_COPY)]
    pkg = sharing.package("Home", home, labels(tmp_path, [("2026-02-03", "F001", "ghost_data")]), None)
    assert all(s["home_test"]["passed"] for s in pkg["skills"])
    new = [case(5, "F101", EV_COPY), case(6, "F101", EV_NORMAL)]           # a copy that was real data
    got = sharing.receive(pkg, new, labels(tmp_path, [("2026-02-05", "F101", "no_problem")]))
    assert sharing.ghost_data.SKILL_ID not in got["accepted"]
    assert got["store"].skills[f"{sharing.ghost_data.SKILL_ID}@Home"].state == "retired"
    assert sharing.late_report.SKILL_ID in got["accepted"]


def test_skill_tier_uses_only_accepted_skills():
    late = case(4, "F001", EV_NORMAL, reported_at="2026-02-06 09:00")
    copy = case(5, "F001", EV_COPY)
    tier = sharing.skill_tier_with([sharing.late_report.SKILL_ID])
    assert tier(late) == ("late_report", 1.0)
    assert tier(copy) is None                                            # ghost skill not accepted
    assert tier(dict(copy, evidence={"flagged_disease": "ALL", "missing": True})) == ("missing_report", 1.0)


def test_save_and_load(tmp_path):
    pkg = {"from": "Home", "skills": []}
    sharing.save(pkg, tmp_path / "p.json")
    assert sharing.load(tmp_path / "p.json") == pkg
