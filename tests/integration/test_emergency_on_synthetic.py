"""During E1 the officer reads fewer lines, every health alert is still shown, and blind spots appear."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments"))

import emergency_compare  # noqa: E402
import run_daily          # noqa: E402


def test_flood_reports(tmp_path):
    r = run_daily.run(out_dir=tmp_path)
    rows = emergency_compare.compare(r)
    assert len(rows) == 15                                             # E1 lasts 15 days
    assert sum(x["emergency_lines"] for x in rows) < sum(x["normal_lines"] for x in rows)
    flood_health = [a for a in r["alerts"] if "2026-06-01" <= a["date"] <= "2026-06-15"
                    and a["facility_id"] in {"F007", "F008", "F009", "F010"}
                    and a["answer"] in ("outbreak", "typing_error", "ghost_data")]
    assert sum(x["urgent"] for x in rows) == len(flood_health)        # no health alert is hidden
    assert sum(x["blind_spots"] for x in rows) > 0
