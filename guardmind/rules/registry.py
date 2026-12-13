"""Rule registry: which rules apply on a given date in a given district."""
import csv
from dataclasses import dataclass
from datetime import date


@dataclass
class RuleVersion:
    version: str
    valid_from: date
    valid_to: date | None      # None means still in force
    emergency: bool
    emergency_type: str
    area: str                  # a district name, or "all"
    change: str

    def applies(self, day: date, district: str) -> bool:
        if day < self.valid_from:
            return False
        if self.valid_to is not None and day > self.valid_to:
            return False
        return self.area == "all" or self.area == district


@dataclass
class ActiveRules:
    base: RuleVersion                 # the normal rule version (e.g. R2)
    emergency: RuleVersion | None     # an active emergency (e.g. E1), or None


def load_rules(path: str) -> list[RuleVersion]:
    rules = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            rules.append(RuleVersion(
                version=row["version"],
                valid_from=date.fromisoformat(row["valid_from"]),
                valid_to=date.fromisoformat(row["valid_to"]) if row["valid_to"] else None,
                emergency=row["emergency"] == "yes",
                emergency_type=row["emergency_type"],
                area=row["area"],
                change=row["change"],
            ))
    return rules


def rules_for(rules: list[RuleVersion], day: date, district: str) -> ActiveRules:
    matching = [r for r in rules if r.applies(day, district)]
    base = [r for r in matching if not r.emergency]
    if len(base) != 1:
        raise ValueError(f"Expected exactly 1 normal rule on {day} in {district}, found {len(base)}")
    emergencies = [r for r in matching if r.emergency]
    return ActiveRules(base=base[0], emergency=emergencies[0] if emergencies else None)
