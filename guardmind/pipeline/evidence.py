"""Evidence for a flagged facility-day: aggregate numbers only, worked out by code.

Code does all the arithmetic, so agents and skills never have to compare numbers
themselves. Shared by skills, memory, agents and the pipeline.
"""
import csv
import math
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

DISEASES = ["Diarrhoea", "Malaria", "Measles"]
NEIGHBOUR_RAISED_AT = 2.0      # a neighbour counts as raised at 2x its own normal


@dataclass
class Data:
    counts: dict          # (day, facility, disease) -> count
    reported: dict        # (day, facility) -> reported_at; absent = missing report
    facilities: dict      # facility_id -> row of facilities.csv
    labels: list          # rows of labels.csv (answer key, never shown to agents)


def load(data_dir="data/synthetic") -> Data:
    d = Path(data_dir)
    counts, reported = {}, {}
    for r in csv.DictReader(open(d / "daily_counts.csv", newline="", encoding="utf-8")):
        day = date.fromisoformat(r["date"])
        counts[(day, r["facility_id"], r["disease"])] = int(r["count"])
        reported[(day, r["facility_id"])] = r["reported_at"]
    facilities = {r["facility_id"]: r for r in csv.DictReader(open(d / "facilities.csv", newline="", encoding="utf-8"))}
    labels = list(csv.DictReader(open(d / "labels.csv", newline="", encoding="utf-8")))
    return Data(counts, reported, facilities, labels)


def ratio_to_normal(data: Data, day, fac, disease):
    """Today's count, the average of the 14 days before, and the ratio between them."""
    past = [data.counts[(day - timedelta(k), fac, disease)] for k in range(1, 15)
            if (day - timedelta(k), fac, disease) in data.counts]
    today = data.counts.get((day, fac, disease))
    if today is None or not past:
        return today, None, None
    avg = sum(past) / len(past)
    return today, round(avg, 1), round(today / max(avg, 0.5), 2)


def _pmf(k, lam):
    lam = max(lam, 0.5)
    return math.exp(-lam) * lam ** k / math.factorial(k)


def evidence(data: Data, day, fac, flagged: str) -> dict:
    """Numbers about one facility-day. `flagged` is a disease name or 'ALL'."""
    if (day, fac) not in data.reported:
        return {"flagged_disease": flagged, "missing": True}
    neighbours = data.facilities[fac]["neighbours"].split(";")
    diseases = {}
    for x in DISEASES:
        count, avg, ratio = ratio_to_normal(data, day, fac, x)
        raised = sum(1 for n in neighbours
                     if (ratio_to_normal(data, day, n, x)[2] or 0) >= NEIGHBOUR_RAISED_AT)
        diseases[x] = {"count": count, "avg_14d": avg, "ratio": ratio,
                       "yesterday_ratio": ratio_to_normal(data, day - timedelta(1), fac, x)[2],
                       "neighbours_raised": f"{raised} of {len(neighbours)}"}
    today = [data.counts[(day, fac, x)] for x in DISEASES]
    same_as, chance = None, None
    for back in range(1, 8):
        if today == [data.counts.get((day - timedelta(back), fac, x)) for x in DISEASES]:
            same_as = back
            chance = round(math.prod(_pmf(data.counts[(day, fac, x)], diseases[x]["avg_14d"] or 0)
                                     for x in DISEASES), 4)
            break
    extra_zero = None
    if flagged in diseases:
        v = diseases[flagged]
        extra_zero = bool(v["count"] and v["count"] % 10 == 0 and v["avg_14d"]
                          and v["count"] / 10 <= 2 * v["avg_14d"])
    return {"flagged_disease": flagged, "missing": False, "diseases": diseases,
            "all_counts_same_as_days_back": same_as, "copy_chance": chance,
            "extra_zero": extra_zero}
