"""Every case the flagger makes from the synthetic data must pass the verifier."""
from guardmind.pipeline import evidence as ev, flagger, verifier
from guardmind.rules.registry import load_rules


def test_all_flagger_cases_verify():
    data = ev.load("data/synthetic")
    rules = load_rules("data/synthetic/rules.csv")
    cases = flagger.to_cases(flagger.run(data, rules), data, rules)
    bad = [(c["id"], r["mismatches"]) for c in cases if not (r := verifier.verify(data, c, rules))["ok"]]
    assert bad == []
