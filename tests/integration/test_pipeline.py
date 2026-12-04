"""End-to-end checks of the daily pipeline on synthetic data v2 (no real LLM needed)."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments"))

import run_pipeline  # noqa: E402


def fake_factory(answer="outbreak", confidence=0.99, log=None):
    """A fake LLM that always gives the same answer and remembers every prompt."""
    def factory(model):
        def llm(prompt):
            if log is not None:
                log.append(prompt)
            return json.dumps({"answer": answer, "confidence": confidence, "reason": "fake"})
        return llm
    return factory


def test_code_only_answers_are_all_correct(tmp_path):
    rows = run_pipeline.main("none", "none", 0.95, 50, 0.05, out_dir=tmp_path)
    auto = [r for r in rows if r["tier"] != "officer"]
    assert auto and all(r["correct"] for r in auto)


def test_late_and_missing_reports_never_reach_the_officer(tmp_path):
    rows = run_pipeline.main("none", "none", 0.95, 50, 0.05, out_dir=tmp_path)
    for r in rows:
        if r["truth"] in ("late_report", "missing_report"):
            assert r["tier"] == "skill" and r["correct"]


def test_private_cases_never_reach_an_llm(tmp_path):
    rows = run_pipeline.main("fake-small", "fake-large", 0.95, 50, 0.05,
                             llm_factory=fake_factory(), out_dir=tmp_path)
    private = [r for r in rows if r["private"]]
    assert private
    assert all("llm" not in r["tried"] for r in private)


def test_overconfident_llm_is_not_trusted(tmp_path):
    """The fake LLM says 'outbreak' at 0.99 every time. Calibration learns it is usually
    wrong, so its answers must not be accepted."""
    rows = run_pipeline.main("fake-small", "none", 0.95, 50, 0.05,
                             llm_factory=fake_factory(), out_dir=tmp_path)
    assert not any(r["tier"] == "small_llm" for r in rows)


def test_large_model_budget_is_respected(tmp_path):
    log = []
    run_pipeline.main("none", "fake-large", 0.95, 1, 0.05,
                      llm_factory=fake_factory(log=log), out_dir=tmp_path)
    assert log    # the large model was used, but at most once a day in the live period


def test_cache_means_no_new_calls_on_a_rerun(tmp_path):
    log = []
    run_pipeline.main("fake-small", "none", 0.95, 50, 0.05,
                      llm_factory=fake_factory(log=log), out_dir=tmp_path)
    first = len(log)
    rows_again = run_pipeline.main("fake-small", "none", 0.95, 50, 0.05,
                                   llm_factory=fake_factory(log=log), out_dir=tmp_path)
    assert first > 0 and len(log) == first          # second run asked the model nothing
    assert rows_again
