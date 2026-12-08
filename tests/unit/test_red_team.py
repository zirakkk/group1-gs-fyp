"""Red-team agent: edits are applied to a copy, malformed LLM attacks are dropped."""
import json
from datetime import date, timedelta

from guardmind.agents import red_team
from guardmind.pipeline.evidence import DISEASES, Data

D0 = date(2026, 5, 1)
FACS = {"F001": {"facility_id": "F001", "neighbours": "F002", "private": "no", "district": "Quetta"},
        "F002": {"facility_id": "F002", "neighbours": "F001", "private": "no", "district": "Quetta"}}


def make_data():
    counts, reported = {}, {}
    for k in range(-20, 10):
        day = D0 + timedelta(k)
        for f in FACS:
            reported[(day, f)] = f"{day} 15:00"
            for i, x in enumerate(DISEASES):
                counts[(day, f, x)] = [12 + k % 5, 0, 3][i]
    return Data(counts, reported, FACS, [])


def test_copy_nudge_and_original_untouched():
    data = make_data()
    before = dict(data.counts)
    attack = {"intended": "ghost_data", "edits": [{"op": "nudge", "day": 0, "disease": "Measles", "by": 1},
                                                  {"op": "copy", "day": 0, "from_days_back": 10}]}
    new, days = red_team.apply(data, attack, "F001", D0)
    src = D0 - timedelta(10)
    assert new.counts[(D0, "F001", "Diarrhoea")] == data.counts[(src, "F001", "Diarrhoea")]
    assert new.counts[(D0, "F001", "Measles")] == data.counts[(src, "F001", "Measles")] + 1   # copy first, then nudge
    assert days == [D0] and data.counts == before


def test_scale_swap_and_neighbours():
    data = make_data()
    attack = {"intended": "outbreak", "edits": [{"op": "scale", "day": 1, "disease": "Diarrhoea", "factor": 3},
                                                {"op": "swap_digits", "day": 2, "disease": "Diarrhoea"},
                                                {"op": "scale_neighbours", "day": 1, "disease": "Diarrhoea", "factor": 2}]}
    new, days = red_team.apply(data, attack, "F001", D0)
    d1, d2 = D0 + timedelta(1), D0 + timedelta(2)
    assert new.counts[(d1, "F001", "Diarrhoea")] == 3 * data.counts[(d1, "F001", "Diarrhoea")]
    assert new.counts[(d2, "F001", "Diarrhoea")] == int(str(data.counts[(d2, "F001", "Diarrhoea")])[::-1])
    assert new.counts[(d1, "F002", "Diarrhoea")] == 2 * data.counts[(d1, "F002", "Diarrhoea")]


def test_edit_that_changes_nothing_is_ignored():
    attack = {"intended": "typing_error", "edits": [{"op": "scale", "day": 0, "disease": "Malaria", "factor": 10}]}
    assert red_team.apply(make_data(), attack, "F001", D0)[1] == []          # 0 x 10 is still 0


def test_parse_keeps_only_valid_attacks():
    good = {"name": "a", "intended": "outbreak", "idea": "x",
            "edits": [{"op": "scale", "day": 0, "disease": "Malaria", "factor": 2.0}]}
    bad = [dict(good, intended="fraud"),                                              # unknown type
           dict(good, edits=[{"op": "delete_all", "day": 0}]),                        # unknown op
           dict(good, edits=[{"op": "scale", "day": 9, "disease": "Malaria", "factor": 2}]),   # day out of range
           dict(good, edits=[{"op": "scale", "day": 0, "disease": "Cholera", "factor": 2}]),   # unknown disease
           dict(good, edits=[{"op": "scale", "day": 0, "disease": "Malaria", "factor": 99}])]  # factor too big
    got = red_team.parse_attacks(json.dumps({"attacks": [good] + bad}))
    assert len(got) == 1 and got[0]["by"] == "llm"
    assert red_team.parse_attacks("not json") == []


def test_agent_prompt_has_rules_but_no_data():
    seen = []
    agent = red_team.RedTeam(lambda p: seen.append(p) or json.dumps({"attacks": []}))
    assert agent.propose(3) == []
    assert "7 days" in seen[0] and "F001" not in seen[0] and "Quetta" not in seen[0]
