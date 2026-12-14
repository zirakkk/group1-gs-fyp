"""An unreachable LLM must not stop the daily run: the tier gives no answer and the case moves up."""
import urllib.error
from datetime import date

from guardmind.agents.reporter import Reporter
from guardmind.memory.case_store import CaseStore
from guardmind.pipeline import daily


def down(prompt):
    raise urllib.error.URLError("connection refused")


def test_llm_tier_returns_none_when_model_is_down():
    tier = daily.LLMTier(down, daily.MemoryTier(CaseStore()), {})
    case = {"evidence": {"flagged_disease": "Malaria", "missing": False}, "private": False}
    assert tier(case) is None
    assert tier.calls == 1 and tier.failures == 1


def test_reporter_falls_back_to_template_when_model_is_down():
    case = {"date": date(2026, 5, 1), "facility": "F001", "reported_at": None, "private": False,
            "evidence": {"flagged_disease": "ALL", "missing": True}}
    msg = Reporter(down).write(case, "missing_report", "Quetta RHC A")
    assert msg["source"] == "template" and "Quetta RHC A" in msg["en"]
