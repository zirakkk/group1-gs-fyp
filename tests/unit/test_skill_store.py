import pytest

from guardmind.skills.skill_store import Skill, SkillStore


def make_skill(**changes):
    values = dict(skill_id="S1", case_type="late_report", rule_version="R1", emergency=None,
                  source_case_ids=["C1", "C2", "C3"])
    values.update(changes)
    return Skill(**values)


def store_with(skill=None):
    store = SkillStore()
    store.add(skill or make_skill())
    return store


def test_new_skill_must_be_draft():
    with pytest.raises(ValueError):
        SkillStore().add(make_skill(state="active"))


def test_duplicate_skill_is_refused():
    store = store_with()
    with pytest.raises(ValueError):
        store.add(make_skill())


def test_draft_cannot_jump_to_active():
    with pytest.raises(ValueError):
        store_with().move("S1", "active")


def test_three_shadow_agreements_make_it_active():
    store = store_with()
    store.move("S1", "shadow")
    for _ in range(3):
        store.record_shadow_result("S1", agreed_with_officer=True)
    assert store.skills["S1"].state == "active"


def test_one_shadow_disagreement_retires_it():
    store = store_with()
    store.move("S1", "shadow")
    store.record_shadow_result("S1", agreed_with_officer=False)
    assert store.skills["S1"].state == "retired"


def test_retired_skill_can_never_move_again():
    store = store_with()
    store.move("S1", "retired")
    for state in ["draft", "shadow", "active", "paused"]:
        with pytest.raises(ValueError):
            store.move("S1", state)


def test_rule_change_pauses_then_reactivates():
    store = store_with()
    store.move("S1", "shadow")
    store.move("S1", "active")
    store.move("S1", "paused")
    store.move("S1", "active")
    assert store.skills["S1"].state == "active"


def active_store():
    store = store_with()
    store.move("S1", "shadow")
    store.move("S1", "active")
    return store


def test_bad_skill_retires_after_five_wrong_uses():
    store = active_store()
    for _ in range(4):
        store.record_use("S1", was_correct=False)
    assert store.skills["S1"].state == "active"       # 4 uses: too early to judge
    store.record_use("S1", was_correct=False)
    assert store.skills["S1"].state == "retired"      # 5th: track record 1/7 = 0.14 < 0.3


def test_good_skill_stays_active():
    store = active_store()
    for correct in [True, True, False, True, True]:
        store.record_use("S1", was_correct=correct)
    assert store.skills["S1"].state == "active"       # track record 5/7 = 0.71


def test_only_active_skills_can_be_used():
    store = store_with()                              # still a draft
    with pytest.raises(ValueError):
        store.record_use("S1", was_correct=True)


def test_find_active_filters():
    store = active_store()
    assert len(store.find_active("late_report", "R1", None)) == 1
    assert store.find_active("outbreak", "R1", None) == []      # other case type
    assert store.find_active("late_report", "R2", None) == []   # other rule version
    assert store.find_active("late_report", "R1", "E1") == []   # emergency mode


def test_store_has_no_delete():
    assert not hasattr(SkillStore(), "delete")
