"""Zhob: the district generator is reproducible, re-testing retires the ghost skill, and the
re-tested skills give no wrong automatic answer."""
import hashlib
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments"))

import run_daily       # noqa: E402
import skill_sharing   # noqa: E402
from guardmind.data import generate_district, generate_synthetic  # noqa: E402
from guardmind.skills import sharing  # noqa: E402


def md5(p):
    return hashlib.md5(Path(p).read_bytes()).hexdigest()


def test_zhob_data_is_reproducible(tmp_path):
    saved = {k: getattr(generate_synthetic, k) for k in ("FACILITIES", "LEVELS", "FLOOD_AREA", "FAC", "NEIGHBOURS", "DISTRICT")}
    try:
        generate_district.use_district()
        g = generate_synthetic.Generator(generate_district.SEED)
        g.build()
        g.write(tmp_path)
    finally:
        for k, v in saved.items():
            setattr(generate_synthetic, k, v)
    for f in ("daily_counts.csv", "labels.csv", "facilities.csv"):
        assert md5(tmp_path / f) == md5(Path("data/district_zhob") / f), f


def test_retest_protects_zhob(tmp_path):
    pkg = sharing.package("Quetta+Pishin", skill_sharing.calib_cases("data/synthetic"), "data/synthetic/labels.csv", None)
    got = sharing.receive(pkg, skill_sharing.calib_cases("data/district_zhob"), "data/district_zhob/labels.csv")
    assert sharing.ghost_data.SKILL_ID not in got["accepted"]
    assert sharing.late_report.SKILL_ID in got["accepted"]
    r = run_daily.run(data_dir="data/district_zhob", out_dir=tmp_path, skill_tier=sharing.skill_tier_with(got["accepted"]))
    auto = [x for x in r["rows"] if x["tier"] != "officer"]
    assert len(auto) > 60 and all(x["answer"] == x["truth"] for x in auto)
