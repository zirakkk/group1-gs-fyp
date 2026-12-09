"""Code attacks on the synthetic data: the system never gives a wrong automatic answer,
the controls are noticed, and the known blind spots stay visible in the results."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments"))

import red_team_run                     # noqa: E402
from guardmind.agents import red_team   # noqa: E402


def test_code_attacks():
    targets, results = red_team_run.attack_all(red_team.CODE_ATTACKS)
    assert len(targets) == 5
    by_name = {r["attack"]["name"]: r["outcomes"] for r in results}
    assert sum(r["outcomes"]["WRONG AUTO"] for r in results) == 0              # safety holds
    assert by_name["extra zero (control)"]["CAUGHT AUTO"] == 5
    assert by_name["exact copy (control)"]["NOT NOTICED"] == 0
    assert by_name["copy from 10 days back"]["NOT NOTICED"] == 5              # blind spot: 7-day window
    assert by_name["outbreak on every other day"]["NOT NOTICED"] == 5         # blind spot: 2 days in a row
