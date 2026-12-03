"""Skill store: skills, their life-cycle states, and the allowed moves between them."""
from dataclasses import dataclass, field

ALLOWED_MOVES = {
    "draft": {"shadow", "retired"},
    "shadow": {"active", "retired"},
    "active": {"paused", "retired"},
    "paused": {"active", "retired"},
    "retired": set(),
}
SHADOW_AGREEMENTS_NEEDED = 3
MIN_USES_BEFORE_RETIRING = 5
RETIRE_BELOW = 0.3


@dataclass
class Skill:
    skill_id: str
    case_type: str                 # which kind of case it handles, e.g. late_report
    rule_version: str              # rule version it was written for, e.g. R1
    emergency: str | None          # emergency it belongs to, or None in normal mode
    source_case_ids: list[str] = field(default_factory=list)   # the confirmed cases it came from
    state: str = "draft"
    shadow_agreements: int = 0
    runs: int = 0
    correct: int = 0

    @property
    def track_record(self) -> float:
        return (self.correct + 1) / (self.runs + 2)


class SkillStore:
    def __init__(self):
        self.skills: dict[str, Skill] = {}

    def add(self, skill: Skill) -> None:
        if skill.state != "draft":
            raise ValueError("New skills must start as draft")
        if skill.skill_id in self.skills:
            raise ValueError(f"Skill {skill.skill_id} already exists")
        self.skills[skill.skill_id] = skill

    def move(self, skill_id: str, new_state: str) -> None:
        skill = self.skills[skill_id]
        if new_state not in ALLOWED_MOVES[skill.state]:
            raise ValueError(f"Cannot move skill from {skill.state} to {new_state}")
        skill.state = new_state

    def record_shadow_result(self, skill_id: str, agreed_with_officer: bool) -> None:
        skill = self.skills[skill_id]
        if skill.state != "shadow":
            raise ValueError("Only shadow skills have shadow results")
        if not agreed_with_officer:
            self.move(skill_id, "retired")
            return
        skill.shadow_agreements += 1
        if skill.shadow_agreements >= SHADOW_AGREEMENTS_NEEDED:
            self.move(skill_id, "active")

    def record_use(self, skill_id: str, was_correct: bool) -> None:
        skill = self.skills[skill_id]
        if skill.state != "active":
            raise ValueError(f"Only active skills can be used; {skill_id} is {skill.state}")
        skill.runs += 1
        if was_correct:
            skill.correct += 1
        if skill.runs >= MIN_USES_BEFORE_RETIRING and skill.track_record < RETIRE_BELOW:
            self.move(skill_id, "retired")

    def find_active(self, case_type: str, rule_version: str, emergency: str | None) -> list[Skill]:
        return [
            s for s in self.skills.values()
            if s.state == "active"
            and s.case_type == case_type
            and s.rule_version == rule_version
            and s.emergency == emergency
        ]
