"""Reporter agent with fake LLMs: good replies are used, every bad reply falls back to a template."""
import json
from datetime import date

from guardmind.agents import reporter
from guardmind.agents.reporter import Reporter

EV = {"flagged_disease": "Malaria", "missing": False, "all_counts_same_as_days_back": None,
      "copy_chance": None, "extra_zero": False,
      "diseases": {"Diarrhoea": {"count": 12, "avg_14d": 11.0, "ratio": 1.09},
                   "Malaria": {"count": 31, "avg_14d": 9.5, "ratio": 3.26},
                   "Measles": {"count": 2, "avg_14d": 2.1, "ratio": 0.95}}}
CASE = {"id": "X1", "date": date(2026, 4, 2), "facility": "F003", "private": False,
        "evidence": EV, "reported_at": "2026-04-02 15:00"}


def fake(reply):
    calls = []

    def llm(prompt):
        calls.append(prompt)
        return reply if isinstance(reply, str) else json.dumps(reply)
    llm.calls = calls
    return llm


GOOD = {"en": "{facility} reported {count} {disease} cases on {date} against a normal of {avg}; please check.",
        "ur": "{facility} میں {date} کو {disease} کے {count} کیس آئے، معمول {avg} ہے؛ جانچ کریں۔"}


def test_good_reply_is_used_and_numbers_come_from_code():
    out = Reporter(fake(GOOD)).write(CASE, "outbreak", "Quetta BHU B")
    assert out["source"] == "llm"
    assert out["en"] == "Quetta BHU B reported 31 Malaria cases on 2026-04-02 against a normal of 9.5; please check."
    assert "31" in out["ur"] and "Quetta BHU B" in out["ur"]


def test_prompt_never_contains_the_real_numbers():
    llm = fake(GOOD)
    Reporter(llm).write(CASE, "outbreak", "Quetta BHU B")
    assert "31" not in llm.calls[0] and "9.5" not in llm.calls[0] and "Quetta" not in llm.calls[0]


def test_reply_with_a_digit_is_refused():
    bad = dict(GOOD, en="{facility} reported 31 {disease} cases on {date}, normal {avg}, count {count}.")
    assert Reporter(fake(bad)).write(CASE, "outbreak")["source"] == "template"


def test_reply_with_an_urdu_digit_is_refused():
    bad = dict(GOOD, ur=GOOD["ur"] + " ۳۱")
    assert Reporter(fake(bad)).write(CASE, "outbreak")["source"] == "template"


def test_missing_or_unknown_placeholder_is_refused():
    missing = dict(GOOD, ur="{facility} میں {disease} کے کیس زیادہ ہیں۔")
    unknown = dict(GOOD, en=GOOD["en"] + " {officer_name}")
    assert Reporter(fake(missing)).write(CASE, "outbreak")["source"] == "template"
    assert Reporter(fake(unknown)).write(CASE, "outbreak")["source"] == "template"


def test_blaming_words_are_refused():
    bad = dict(GOOD, en="Fraud at {facility}: {count} {disease} on {date}, normal {avg}.")
    assert Reporter(fake(bad)).write(CASE, "outbreak")["source"] == "template"


def test_prose_or_broken_json_falls_back():
    for reply in ("Sure! Here is the message.", '{"en": "only english"}', "{not json}"):
        assert Reporter(fake(reply)).write(CASE, "outbreak")["source"] == "template"


def test_private_case_never_reaches_the_llm():
    llm = fake(GOOD)
    out = Reporter(llm).write(dict(CASE, private=True), "outbreak")
    assert llm.calls == [] and out["source"] == "template"


def test_no_alert_for_no_problem():
    assert Reporter(fake(GOOD)).write(CASE, "no_problem") is None


def test_every_template_fills_without_digits_left_out():
    cases = {
        "outbreak": CASE, "typing_error": CASE,
        "ghost_data": dict(CASE, evidence=dict(EV, all_counts_same_as_days_back=3)),
        "late_report": dict(CASE, reported_at="2026-04-04 09:00"),
        "missing_report": dict(CASE, evidence={"flagged_disease": "ALL", "missing": True}, reported_at=None),
    }
    for answer, case in cases.items():
        out = Reporter().write(case, answer)
        assert out["source"] == "template" and "{" not in out["en"] + out["ur"], answer
    assert "2026-03-30" in Reporter().write(cases["ghost_data"], "ghost_data")["en"]
    assert "2 day(s) late" in Reporter().write(cases["late_report"], "late_report")["en"]


def test_templates_themselves_follow_the_rules():
    for answer, t in reporter.TEMPLATES.items():
        assert reporter.check_reply(json.dumps(t), answer) == t, answer


def test_wording_is_asked_once_per_cause():
    llm = fake(GOOD)
    rep = Reporter(llm)
    first = rep.write(CASE, "outbreak", "A")
    second = rep.write(dict(CASE, facility="F009"), "outbreak", "B")
    assert len(llm.calls) == 1
    assert first["en"].startswith("A ") and second["en"].startswith("B ")
