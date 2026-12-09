from guardmind.agents.investigator import Investigator, parse_reply, CAUSES
from guardmind.escalation.router import Router

EVIDENCE = {"count": 92, "avg_14d": 20.5, "ratio": 4.49}
GOOD = '{"answer": "outbreak", "confidence": 0.8, "reason": "count is 4.5x the average"}'


class FakeLLM:
    """Returns a fixed reply and remembers every prompt it was sent."""
    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        return self.reply


def test_good_reply_is_read():
    assert parse_reply(GOOD, CAUSES)["answer"] == "outbreak"


def test_reply_with_extra_text_is_still_read():
    assert parse_reply("Sure! Here it is: " + GOOD + " Hope this helps.", CAUSES)["confidence"] == 0.8


def test_unknown_answer_is_refused():
    assert parse_reply('{"answer": "flood", "confidence": 0.9}', CAUSES) is None


def test_prose_is_refused():
    assert parse_reply("I think it is probably an outbreak.", CAUSES) is None


def test_bad_confidence_is_refused():
    assert parse_reply('{"answer": "outbreak", "confidence": 1.7}', CAUSES) is None
    assert parse_reply('{"answer": "outbreak", "confidence": "high"}', CAUSES) is None


def test_ask_returns_answer_and_confidence():
    inv = Investigator(FakeLLM(GOOD))
    assert inv.ask({"evidence": EVIDENCE}) == ("outbreak", 0.8)
    assert inv.last_reply["reason"]


def test_private_case_never_reaches_the_llm():
    llm = FakeLLM(GOOD)
    assert Investigator(llm).ask({"evidence": EVIDENCE, "private": True}) is None
    assert llm.prompts == []


def test_prompt_has_evidence_and_at_most_three_examples():
    llm = FakeLLM(GOOD)
    examples = [({"ratio": 4.1}, "outbreak"), ({"ratio": 9.0}, "typing_error"),
                ({"ratio": 1.0}, "ghost_data"), ({"ratio": 2.2}, "no_problem")]
    Investigator(llm).ask({"evidence": EVIDENCE, "examples": examples})
    prompt = llm.prompts[0]
    assert "4.49" in prompt
    assert "true cause: ghost_data" in prompt
    assert prompt.count("true cause:") == 3


def test_prompt_says_none_without_examples():
    llm = FakeLLM(GOOD)
    Investigator(llm).ask({"evidence": EVIDENCE})
    assert "(none)" in llm.prompts[0]


def test_bad_reply_makes_router_move_up():
    inv = Investigator(FakeLLM("no idea, sorry"))
    big = lambda case: ("outbreak", 0.95)
    r = Router([("small_llm", inv.ask), ("large_llm", big)])
    assert r.route({"evidence": EVIDENCE}).tier == "large_llm"


def test_guide_is_added_only_when_given():
    with_guide = Investigator(FakeLLM(GOOD), guide="- outbreak: high").build_prompt(EVIDENCE, [])
    without = Investigator(FakeLLM(GOOD)).build_prompt(EVIDENCE, [])
    assert "How each cause looks:" in with_guide and "- outbreak: high" in with_guide
    assert "How each cause looks:" not in without
