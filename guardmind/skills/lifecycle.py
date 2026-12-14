"""Skill life cycle inside the daily run (synopsis 5.2, decision 0004).

Each skill is held per scope: one rule version and one mode (normal, or an emergency such as E1).
In each scope a skill moves draft -> shadow -> active, using the skill store and the skill tester:
- draft: once officers have confirmed MIN_CONFIRMED cases of the skill's type in this scope, the
  skill is tested on every confirmed case of the scope (its own type and all others). It must
  raise no false alarm (and, for exact skills, miss nothing) or it is retired in this scope.
- shadow: it answers beside the officer and becomes active after SHADOW_AGREEMENTS_NEEDED
  agreements; one disagreement retires it.
- active: it answers cases on its own. Audited answers count towards its track record, and the
  skill store retires it if that record falls too low.

A new rule version or an emergency is a new scope, so every skill is re-tested on cases confirmed
under the new rules before it may answer again. Nothing carries over silently.

A missing report is not a learned skill: no report was received, which is a fact in the data.
"""
from guardmind.skills import sharing, tester
from guardmind.skills.skill_store import Skill, SkillStore

MIN_CONFIRMED = 3          # agreeing confirmed cases needed before a skill is tested (synopsis A.3)


class SkillLifecycle:
    def __init__(self, skills=None):
        self.skills = skills or sharing.SHAREABLE   # skill_id -> (case type, allow misses, run(case), settings)
        self.store = SkillStore()
        self.confirmed = {}                         # scope -> [(case, officer's cause)]
        self.last = None                            # key of the skill that gave the last answer
        self.answers = []                           # (case id, skill key) for every skill answer

    @staticmethod
    def scope(case):
        return case["rule_version"], case["emergency"]

    def key(self, skill_id, scope):
        return f"{skill_id}@{scope[0]}/{scope[1] or 'normal'}"

    def fires(self, skill_id, case) -> bool:
        return not case["evidence"].get("missing") and bool(self.skills[skill_id][2](case))

    def tier(self, case):
        """Router tier: (answer, 1.0) from a skill that is active in this case's scope, or None."""
        self.last = None
        if case["evidence"].get("missing"):
            return ("missing_report", 1.0)
        for sid, (case_type, *_) in self.skills.items():
            k = self.key(sid, self.scope(case))
            skill = self.store.skills.get(k)
            if skill and skill.state == "active" and self.fires(sid, case):
                self.last = k
                self.answers.append((case["id"], k))
                return (case_type, 1.0)
        return None

    def observe(self, case, truth: str) -> None:
        """An officer confirmed this case: shadow skills are compared, then drafts are tested."""
        scope = self.scope(case)
        for sid, (case_type, allow_misses, *_) in self.skills.items():
            k = self.key(sid, scope)
            skill = self.store.skills.get(k)
            if skill and skill.state == "shadow":
                fired = self.fires(sid, case)
                if fired or (truth == case_type and not allow_misses):
                    self.store.record_shadow_result(k, fired and truth == case_type)
        seen = self.confirmed.setdefault(scope, [])
        seen.append((case, truth))
        for sid, (case_type, allow_misses, *_) in self.skills.items():
            k = self.key(sid, scope)
            positives = {c["id"] for c, t in seen if t == case_type}
            if k in self.store.skills or len(positives) < MIN_CONFIRMED:
                continue
            flagged = {c["id"] for c, _ in seen if self.fires(sid, c)}
            tester.gate(self.store, Skill(k, case_type, scope[0], scope[1], sorted(positives)),
                        flagged, positives, allow_misses)

    def record_audit(self, skill_key: str, was_correct: bool) -> None:
        """An officer audited an active skill's answer."""
        if self.store.skills[skill_key].state == "active":
            self.store.record_use(skill_key, was_correct)
