"""Skill writer agent: proposes a new skill from officer-confirmed cases (decision 0002).

The LLM never writes code. It may only propose a rule: 1 to 4 conditions, each comparing one
evidence field from a fixed list with a number. The rule then has to pass the skill tester
(catch at least one case, zero false alarms) before it can leave draft.
"""
import json

FIELDS = {
    "ratio": "flagged count divided by its 14-day average",
    "yesterday_ratio": "the same ratio for yesterday",
    "neighbours_raised": "number of neighbouring facilities at 2x their normal or more",
    "other_max_ratio": "highest ratio among the other diseases",
    "same_as_days_back": "0, or how many days back an identical day was found",
    "extra_zero": "1 if the count ends in 0 and count/10 is a normal value, else 0",
    "copy_chance": "chance that an identical day happens by coincidence (1 if no identical day)",
}
OPS = {">=": lambda a, b: a >= b, "<=": lambda a, b: a <= b, "==": lambda a, b: a == b}

PROMPT = """You write detection rules for a disease surveillance system in Balochistan.
Propose ONE rule that is true for the "{target}" cases below and false for the other cases.
A false alarm is much worse than a miss: when unsure, make the rule stricter.

Fields you may use:
{fields}

Confirmed "{target}" cases:
{positives}

Confirmed cases of other causes:
{negatives}

Reply with JSON only, no other text:
{{"conditions": [{{"field": "<field>", "op": ">=" or "<=" or "==", "value": <number>}}], "reason": "<one short sentence>"}}
Use 1 to 4 conditions; all of them must be true for the rule to fire."""


def skill_features(ev: dict) -> dict | None:
    """The numbers a written skill may look at (None for a missing report)."""
    if ev.get("missing"):
        return None
    ratios = {x: (v["ratio"] or 0) for x, v in ev["diseases"].items()}
    main = max(ratios, key=ratios.get) if ev["flagged_disease"] == "ALL" else ev["flagged_disease"]
    v = ev["diseases"][main]
    return {"ratio": ratios[main], "yesterday_ratio": v["yesterday_ratio"] or 0,
            "neighbours_raised": int(v["neighbours_raised"].split()[0]),
            "other_max_ratio": max(r for x, r in ratios.items() if x != main),
            "same_as_days_back": ev["all_counts_same_as_days_back"] or 0,
            "extra_zero": int(bool(ev["extra_zero"])),
            "copy_chance": ev["copy_chance"] if ev["copy_chance"] is not None else 1.0}


def parse_rule(text: str) -> list[dict] | None:
    """Read the proposed rule. Anything outside the allowed fields and operators is refused."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        return None
    try:
        conditions = json.loads(text[start:end + 1])["conditions"]
        rule = [{"field": str(c["field"]), "op": str(c["op"]), "value": float(c["value"])}
                for c in conditions]
    except (ValueError, KeyError, TypeError):
        return None
    if not 1 <= len(rule) <= 4:
        return None
    if any(c["field"] not in FIELDS or c["op"] not in OPS for c in rule):
        return None
    return rule


class WrittenSkill:
    def __init__(self, skill_id: str, case_type: str, conditions: list[dict]):
        self.SKILL_ID, self.CASE_TYPE, self.conditions = skill_id, case_type, conditions

    def check(self, ev: dict) -> dict | None:
        f = skill_features(ev)
        if f is None:
            return None
        if all(OPS[c["op"]](f[c["field"]], c["value"]) for c in self.conditions):
            return {"answer": self.CASE_TYPE, "confidence": 1.0}
        return None

    def describe(self) -> str:
        return " and ".join(f"{c['field']} {c['op']} {c['value']:g}" for c in self.conditions)


class SkillWriter:
    def __init__(self, llm, max_examples: int = 8):
        self.llm, self.max_examples = llm, max_examples
        self.last_reply = None

    def build_prompt(self, target: str, positives: list[dict], negatives: list[tuple]) -> str:
        pos = "\n".join(json.dumps(f) for f in positives[:self.max_examples]) or "(none)"
        neg = "\n".join(f"{json.dumps(f)} -> {cause}" for f, cause in negatives[:self.max_examples]) or "(none)"
        fields = "\n".join(f"- {k}: {v}" for k, v in FIELDS.items())
        return PROMPT.format(target=target, fields=fields, positives=pos, negatives=neg)

    def write(self, skill_id: str, target: str, positives, negatives) -> WrittenSkill | None:
        """Needs at least 3 confirmed cases of the target cause."""
        if len(positives) < 3:
            return None
        self.last_reply = self.llm(self.build_prompt(target, positives, negatives))
        rule = parse_rule(self.last_reply)
        return WrittenSkill(skill_id, target, rule) if rule else None
