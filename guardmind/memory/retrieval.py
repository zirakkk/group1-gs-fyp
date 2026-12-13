"""Ranking of eligible cases, and the minimum-match rule."""
from datetime import date

from guardmind.memory.case_store import Case

WEIGHTS = {"relevance": 0.25, "place": 0.25, "recency": 0.25, "track_record": 0.25}


def relevance(query_evidence: dict, case_evidence: dict) -> float:
    keys = [k for k in query_evidence if k in case_evidence]
    if not keys:
        return 0.0
    diffs = []
    for k in keys:
        a, b = float(query_evidence[k]), float(case_evidence[k])
        diffs.append(abs(a - b) / max(abs(a), abs(b), 1.0))
    return max(0.0, 1.0 - sum(diffs) / len(diffs))


def place(facility_id: str, district: str, case: Case) -> float:
    if case.facility_id == facility_id:
        return 1.0
    if case.district == district:
        return 0.7
    return 0.4


def recency(query_date: date, case: Case) -> float:
    days = abs((query_date - case.data_date).days)
    return 0.995 ** days


def track_record(case: Case) -> float:
    return (case.times_helped + 1) / (case.times_retrieved + 2)


def score(query_evidence: dict, facility_id: str, district: str, query_date: date, case: Case) -> float:
    parts = {
        "relevance": relevance(query_evidence, case.evidence),
        "place": place(facility_id, district, case),
        "recency": recency(query_date, case),
        "track_record": track_record(case),
    }
    return sum(WEIGHTS[name] * value for name, value in parts.items())


def retrieve(cases: list[Case], query_evidence: dict, facility_id: str, district: str,
             query_date: date, top_k: int = 3, min_score: float = 0.6) -> list[tuple[float, Case]]:
    """Rank cases; return the top_k as (score, case). Return nothing if the best is below min_score."""
    scored = sorted(
        ((score(query_evidence, facility_id, district, query_date, c), c) for c in cases),
        key=lambda pair: pair[0],
        reverse=True,
    )
    if not scored or scored[0][0] < min_score:
        return []
    return scored[:top_k]
