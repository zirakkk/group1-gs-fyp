from guardmind.escalation.router import Router


def fixed(answer, confidence):
    """A fake tier that always gives the same answer."""
    return lambda case: (answer, confidence)


def cannot_answer(case):
    return None


def ladder(skill, small, large):
    return [("skill", skill), ("small_llm", small), ("large_llm", large)]


def test_confident_skill_answers_and_nothing_else_is_asked():
    r = Router(ladder(fixed("late_report", 1.0), fixed("x", 0.99), fixed("x", 0.99)))
    d = r.route({})
    assert d.tier == "skill" and d.answer == "late_report"
    assert d.tried == ["skill"]


def test_weak_skill_moves_up_to_small_llm():
    r = Router(ladder(fixed("a", 0.5), fixed("outbreak", 0.95), fixed("x", 0.99)))
    d = r.route({})
    assert d.tier == "small_llm" and d.answer == "outbreak"
    assert d.tried == ["skill", "small_llm"]


def test_all_weak_goes_to_officer():
    r = Router(ladder(fixed("a", 0.5), fixed("b", 0.6), fixed("c", 0.7)))
    d = r.route({})
    assert d.tier == "officer" and d.answer is None
    assert d.tried == ["skill", "small_llm", "large_llm", "officer"]


def test_tier_that_cannot_answer_is_passed_over():
    r = Router(ladder(cannot_answer, fixed("outbreak", 0.95), fixed("x", 0.99)))
    assert r.route({}).tier == "small_llm"


def test_threshold_is_inclusive():
    r = Router(ladder(fixed("a", 0.9), fixed("x", 0.99), fixed("x", 0.99)))
    assert r.route({}).tier == "skill"


def test_private_case_never_reaches_an_llm():
    r = Router(ladder(fixed("a", 0.5), fixed("b", 0.99), fixed("c", 0.99)))
    d = r.route({"private": True})
    assert d.tier == "officer"
    assert d.tried == ["skill", "officer"]


def test_large_llm_budget_runs_out():
    r = Router(ladder(fixed("a", 0.5), fixed("b", 0.6), fixed("c", 0.99)),
               large_llm_budget=1)
    assert r.route({}).tier == "large_llm"          # uses the only call
    d = r.route({})
    assert d.tier == "officer"
    assert "large_llm" not in d.tried


def test_new_day_resets_budget():
    r = Router(ladder(fixed("a", 0.5), fixed("b", 0.6), fixed("c", 0.99)),
               large_llm_budget=1)
    r.route({})
    r.new_day()
    assert r.route({}).tier == "large_llm"


def test_audit_always_and_never():
    always = Router(ladder(fixed("a", 1.0), cannot_answer, cannot_answer), audit_rate=1.0)
    never = Router(ladder(fixed("a", 1.0), cannot_answer, cannot_answer), audit_rate=0.0)
    assert always.route({}).audit is True
    assert never.route({}).audit is False


def test_audit_rate_is_about_five_percent():
    r = Router(ladder(fixed("a", 1.0), cannot_answer, cannot_answer))
    audited = sum(r.route({}).audit for _ in range(1000))
    assert 20 <= audited <= 80                       # 2% to 8% of 1000


def test_officer_decisions_are_not_audited():
    r = Router(ladder(fixed("a", 0.1), fixed("b", 0.1), fixed("c", 0.1)), audit_rate=1.0)
    assert r.route({}).audit is False
