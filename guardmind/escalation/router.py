"""Escalation router: sends a case up the ladder until one tier is confident enough.

Ladder: skill -> small LLM -> large LLM -> officer (decision 0004).
- An answer is accepted only if its confidence >= threshold.
- Cases with private data skip the LLM tiers.
- The large LLM has a daily budget; when it runs out, it is skipped.
- A random share of accepted answers (default 5%) also goes to an officer for audit.

Each tier is a function: ask(case) -> (answer, confidence), or None if it cannot answer.
"""
import random
from dataclasses import dataclass, field

LLM_TIERS = {"small_llm", "large_llm"}


@dataclass
class Decision:
    answer: str | None          # None means the officer must decide
    confidence: float
    tier: str                   # tier that answered, or "officer"
    audit: bool = False         # True: an officer also checks this answer
    tried: list[str] = field(default_factory=list)   # tiers asked, in order


class Router:
    def __init__(self, tiers, threshold=0.9, large_llm_budget=100,
                 audit_rate=0.05, seed=0):
        self.tiers = tiers                      # list of (name, ask function)
        self.threshold = threshold
        self.large_llm_budget = large_llm_budget
        self.large_llm_used = 0
        self.audit_rate = audit_rate
        self.rng = random.Random(seed)          # fixed seed: same audits every run

    def new_day(self) -> None:
        """Reset the daily large-LLM budget."""
        self.large_llm_used = 0

    def route(self, case: dict) -> Decision:
        tried = []
        for name, ask in self.tiers:
            if name in LLM_TIERS and case.get("private"):
                continue                        # private data never goes to an LLM
            if name == "large_llm":
                if self.large_llm_used >= self.large_llm_budget:
                    continue                    # budget used up today
                self.large_llm_used += 1
            tried.append(name)
            result = ask(case)
            if result is None:
                continue
            answer, confidence = result
            if confidence >= self.threshold:
                audit = self.rng.random() < self.audit_rate
                return Decision(answer, confidence, name, audit, tried)
        tried.append("officer")
        return Decision(None, 0.0, "officer", False, tried)
