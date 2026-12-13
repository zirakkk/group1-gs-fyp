"""Dashboard: built from the real runs in both modes, and checked at the real BHMIS size."""
import json
import random
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments"))

import dashboard_scale_check as scale  # noqa: E402
import make_dashboard as md            # noqa: E402
import run_daily                       # noqa: E402


def page_data(path):
    blob = re.search(r'<script id="data" type="application/json">(.*?)</script>', Path(path).read_text(encoding="utf-8"), re.S).group(1)
    assert "</script" not in blob                                            # data cannot break the page
    return json.loads(blob.replace("<\\/", "</"))


def test_dashboard_from_real_runs(tmp_path):
    r_home = run_daily.run(out_dir=tmp_path)
    days = md.live_days()
    views = [md.district_view(r_home, "Quetta", days), md.district_view(r_home, "Pishin", days),
             md.district_view(md.zhob_run(), "Zhob", days)]
    built = md.build(views, [], md.load_registry())
    one = page_data(md.write(built, tmp_path / "one" / "index.html"))
    split = page_data(md.write(built, tmp_path / "split" / "index.html", split=True))
    assert one["mode"] == "embedded" and sorted(one["views"]) == ["Pishin", "Quetta", "Zhob"]
    assert split["mode"] == "split" and "views" not in split
    for name, f in split["manifest"]["files"].items():
        assert json.loads((tmp_path / "split" / f).read_text(encoding="utf-8"))["name"] == name     # one file per district
    m = one["manifest"]
    assert len(m["divisions"]) == 11 and set(m["registry"]) == {"Diarrhoea", "Malaria", "Measles"}
    floods = {n: sum(bool(d["emergency"]) for d in s["days"]) for n, s in m["summaries"].items()}
    assert floods == {"Quetta": 0, "Pishin": 15, "Zhob": 15}
    for v in one["views"].values():
        assert v["totals"]["wrong"] == 0 and len(v["days"]) == 91
        assert sum(sum(d["closed"]) for d in v["days"]) == v["totals"]["cases"]
        for d in v["days"]:                                                  # ranked only with enough reports
            for dis, _ in d["rising"]:
                assert v["series"][dis]["r"][v["days"].index(d)] >= md.MIN_REPORTING * len(v["facilities"])
    page = Path(tmp_path / "one" / "index.html").read_text(encoding="utf-8")
    assert "Research" not in page and "Flood mode" not in page


def test_dashboard_at_bhmis_size(tmp_path, monkeypatch):
    monkeypatch.setattr(scale, "N_FAC", 6)                                   # smaller per district, same shape
    rng = random.Random(1)
    registry = {f"P{k:02d}": {"name": f"Primary {k}", "level": "primary"} for k in range(66)}
    registry.update({f"S{k:03d}": {"name": f"Secondary {k}", "level": "secondary"} for k in range(112)})
    names = [n for dv in md.DIVISIONS.values() for n in dv][:41]
    views = [scale.fake_view(n, list(registry), rng) for n in names]
    out = md.write(md.build(views, [], registry), tmp_path / "index.html", split=True)
    d = page_data(out)
    assert len(d["manifest"]["summaries"]) == 41 and len(d["manifest"]["registry"]) == 178
    assert out.stat().st_size < 1_000_000                                    # the page itself stays small
    assert len(list(tmp_path.glob("data/*.json"))) == 41
