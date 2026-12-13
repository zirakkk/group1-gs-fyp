"""Cost study: ours sends fewer large-LLM calls than both baselines and never sends private cases."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "experiments"))

import cost_study  # noqa: E402


def test_counting_stand_in_records_calls():
    log = []
    llm = cost_study.counting_factory(log)("m")
    assert '"confidence": 0.5' in llm("hello") and log == [("m", "hello")]
    assert cost_study.tokens("abcdefgh") == 2


def test_ours_is_cheaper_and_private(tmp_path):
    o, b = cost_study.main(out=tmp_path / "cost.txt")
    large = o["live_calls"]["groq:openai/gpt-oss-120b"]
    assert large < b["one big AI"]["calls"] and large < b["G-Memory-style"]["calls"]
    assert b["G-Memory-style"]["tokens"] > b["one big AI"]["tokens"]          # text memory costs tokens
    assert b["one big AI"]["private_sent"] > 0                                 # baselines leak private cases
    assert o["by_model"]["reporter"]["calls"] == 5
    assert all(x["answer"] == x["truth"] for x in o["auto"])
