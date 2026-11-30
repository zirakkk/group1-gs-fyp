"""Case store: officer-confirmed cases, and the hard filters applied before any agent sees memory."""
from dataclasses import dataclass, field
from datetime import date


@dataclass
class Case:
    case_id: str
    case_type: str            # what was flagged: late_report, missing_report, ghost_data, outbreak, typing_error
    facility_id: str
    district: str
    data_date: date
    rule_version: str         # normal rule version in force, e.g. R1, R2
    emergency: str | None     # active emergency, e.g. E1, or None in normal mode
    evidence: dict            # aggregate numbers only, never private raw data
    answer: str               # the cause the system gave
    confidence: float         # the system's confidence in that answer
    tier: str                 # who answered: skill, small_llm, large_llm, officer
    true_cause: str | None = None     # the cause confirmed by the officer
    confirmed_by: str | None = None   # which officer confirmed it
    allowed_roles: list[str] = field(default_factory=lambda: ["investigator", "skill_writer"])
    times_retrieved: int = 0
    times_helped: int = 0

    @property
    def was_correct(self) -> bool:
        return self.answer == self.true_cause


class CaseStore:
    def __init__(self):
        self.cases: list[Case] = []

    def add(self, case: Case) -> None:
        if case.true_cause is None:
            raise ValueError("Only officer-confirmed cases can be stored")
        if any(c.case_id == case.case_id for c in self.cases):
            raise ValueError(f"Case {case.case_id} is already stored")
        self.cases.append(case)

    def eligible(self, role: str, case_type: str, rule_version: str, emergency: str | None) -> list[Case]:
        """Hard filters, in order: role, confirmed, case type, rule version, mode."""
        return [
            c for c in self.cases
            if role in c.allowed_roles
            and c.true_cause is not None
            and c.case_type == case_type
            and c.rule_version == rule_version
            and c.emergency == emergency
        ]
