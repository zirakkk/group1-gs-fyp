"""End-to-end on the synthetic data, code + memory only (no LLM, so it runs anywhere)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments"))

import run_daily  # noqa: E402


def test_end_to_end_from_raw_data(tmp_path):
    r = run_daily.run(out_dir=tmp_path)
    auto = [x for x in r["rows"] if x["tier"] != "officer"]
    assert len(auto) > 50
    assert all(x["answer"] == x["truth"] for x in auto)          # no wrong automatic answer
    assert r["stopped"] == 0                                      # every flagger case verifies
    assert all("{" not in a["en"] + a["ur"] for a in r["alerts"])
    assert (tmp_path / "daily_alerts.csv").exists()
    assert r["score"]["per_problem"]["missing_report"]["recall"] == 1.0


def test_day_report_groups_alerts():
    alerts = [{"date": "2026-06-05", "answer": "missing_report", "en": "No report from A.", "ur": "اے",
               "decided_by": "skill"},
              {"date": "2026-06-06", "answer": "late_report", "en": "late", "ur": "دیر", "decided_by": "skill"}]
    text = run_daily.day_report(alerts, "2026-06-05")
    assert "1 alert(s)" in text and "## missing report (1)" in text and "late" not in text
