from pytest import approx

from guardmind.escalation.calibration import PlattScaler, brier, choose_threshold, ece


def overconfident_model():
    """Says 0.9 but is right 60% of the time; says 0.3 and is right 20%."""
    scores = [0.9] * 100 + [0.3] * 100
    correct = [True] * 60 + [False] * 40 + [True] * 20 + [False] * 80
    return scores, correct


def test_platt_fixes_an_overconfident_model():
    scores, correct = overconfident_model()
    p = PlattScaler().fit(scores, correct)
    assert abs(p.predict(0.9) - 0.6) < 0.03
    assert abs(p.predict(0.3) - 0.2) < 0.03


def test_calibration_lowers_ece():
    scores, correct = overconfident_model()
    p = PlattScaler().fit(scores, correct)
    before = ece(scores, correct)
    after = ece([p.predict(s) for s in scores], correct)
    assert before == approx(0.2)
    assert after < 0.02


def test_higher_score_means_higher_probability():
    scores, correct = overconfident_model()
    p = PlattScaler().fit(scores, correct)
    assert p.predict(0.2) < p.predict(0.5) < p.predict(0.95)


def test_brier_best_and_worst():
    assert brier([1.0, 0.0], [True, False]) == 0.0
    assert brier([0.0, 1.0], [True, False]) == 1.0


def test_ece_is_zero_when_honest():
    probs = [0.8] * 10
    correct = [True] * 8 + [False] * 2
    assert ece(probs, correct) == approx(0.0)


def test_threshold_keeps_error_within_five_percent():
    probs = [0.95] * 100 + [0.7] * 100
    correct = [True] * 98 + [False] * 2 + [True] * 70 + [False] * 30
    assert choose_threshold(probs, correct) == 0.95      # 0.7 would give 16% wrong


def test_no_safe_threshold_returns_none():
    probs = [0.9] * 100
    correct = [True] * 80 + [False] * 20                 # 20% wrong at any threshold
    assert choose_threshold(probs, correct) is None


def test_too_few_cases_returns_none():
    probs = [0.99] * 5
    correct = [True] * 5
    assert choose_threshold(probs, correct) is None
