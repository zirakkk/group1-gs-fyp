from guardmind.skills import ghost_data, typing_error


def spike(count, avg, ratio, yesterday=1.0, neighbours="0 of 3", extra_zero=True):
    return {"flagged_disease": "Malaria", "missing": False, "extra_zero": extra_zero,
            "all_counts_same_as_days_back": None, "copy_chance": None,
            "diseases": {"Malaria": {"count": count, "avg_14d": avg, "ratio": ratio,
                                     "yesterday_ratio": yesterday, "neighbours_raised": neighbours}}}


def copied(chance, ratios=(1.0, 1.0, 1.0)):
    return {"flagged_disease": "ALL", "missing": False, "extra_zero": None,
            "all_counts_same_as_days_back": 3, "copy_chance": chance,
            "diseases": {x: {"ratio": r} for x, r in zip(["Diarrhoea", "Malaria", "Measles"], ratios)}}


def test_extra_zero_is_a_typing_error():
    assert typing_error.check(spike(60, 6.0, 10.0))["likely_true_count"] == 6


def test_raised_neighbour_is_left_for_next_tier():
    assert typing_error.check(spike(60, 6.0, 10.0, neighbours="1 of 3")) is None


def test_raised_yesterday_is_left_for_next_tier():
    assert typing_error.check(spike(60, 6.0, 10.0, yesterday=3.0)) is None


def test_no_extra_zero_is_left_for_next_tier():
    assert typing_error.check(spike(61, 6.0, 10.2, extra_zero=False)) is None


def test_unlikely_copy_is_ghost_data():
    assert ghost_data.check(copied(0.0005))["answer"] == "ghost_data"


def test_likely_coincidence_is_left_for_next_tier():
    assert ghost_data.check(copied(0.006)) is None


def test_copy_on_an_outbreak_day_is_left_for_next_tier():
    assert ghost_data.check(copied(0.0005, ratios=(3.0, 1.0, 1.0))) is None


def test_missing_day_is_not_a_skill_case():
    assert typing_error.check({"flagged_disease": "Malaria", "missing": True}) is None
    assert ghost_data.check({"flagged_disease": "ALL", "missing": True}) is None
