"""Daily pipeline: every flagged case goes up the ladder until a tier is confident enough.

    skills (late, missing, extra zero, copied day) ──> answer
    memory (best-matching officer-confirmed case) ───> answer if confident
    small LLM (Investigator + memory examples) ──────> answer if confident (skipped for private cases)
    large LLM (same, bigger model) ───────────────────> answer if confident (skipped for private cases)
    officer ─────────────────────────────────────────> confirmed answer goes into the case store

Private cases skip only the two LLM tiers: skills and memory can still answer them
automatically, and the officer gets the ones they cannot answer confidently.

Two phases, like a real roll-out:
1. Calibration period: every tier answers every case beside the officer. We record how
   often each tier is right at each confidence and fit a Platt scaler per tier.
2. Live period: the router uses the calibrated confidences. Only officer-handled and
   audited cases are confirmed and stored, so automatic answers never feed memory unchecked.
"""
import random
from collections import Counter
from datetime import date

from guardmind.agents.investigator import Investigator
from guardmind.escalation.calibration import PlattScaler
from guardmind.escalation.router import Router
from guardmind.memory.case_store import Case, CaseStore
from guardmind.memory.retrieval import retrieve
from guardmind.pipeline.evidence import DISEASES, evidence
from guardmind.rules.registry import rules_for
from guardmind.skills import ghost_data, late_report, typing_error

CAUSES = ["outbreak", "typing_error", "ghost_data", "late_report", "missing_report", "no_problem"]
INVESTIGATOR_CAUSES = ["outbreak", "typing_error", "ghost_data", "no_problem"]
GUIDE = """- outbreak: one disease clearly above normal (ratio about 2 or more), often raised yesterday too, often with neighbours raised.
- typing_error: one disease far above normal at this facility only; extra_zero true means the count looks like a normal value with a 0 added.
- ghost_data: all counts the same as an earlier day and copy_chance very small: copied, not real.
- no_problem: counts close to normal, or a one-day rise with yesterday normal and no neighbour raised, or a copy with a large copy_chance (coincidence)."""


# ---------- cases ----------
def build_cases(data, rules, first: date, last: date, n_normal=15, seed=0) -> list[dict]:
    """Flagged cases between two dates: every labelled case plus some normal days.
    Outbreaks are taken on their second day, because the alert rule needs 2 days in a row."""
    raw = []
    for lab in data.labels:
        if lab["problem"] not in CAUSES:
            continue
        day = date.fromisoformat(lab["date"])
        if lab["problem"] == "outbreak":
            day = date.fromordinal(day.toordinal() + 1)
        if first <= day <= last:
            raw.append((lab["case_id"], day, lab["facility_id"], lab["disease"], lab["problem"]))
    labelled = {(l["date"], l["facility_id"]) for l in data.labels}
    normal = sorted({(d, f) for (d, f) in data.reported
                     if first <= d <= last and (d.isoformat(), f) not in labelled})
    rng = random.Random(seed)
    for i, (d, f) in enumerate(rng.sample(normal, min(n_normal, len(normal))), 1):
        raw.append((f"N{first.month:02d}{i:02d}", d, f, rng.choice(DISEASES), "no_problem"))
    cases = []
    for cid, day, f, dis, truth in sorted(raw, key=lambda r: (r[1], r[0])):
        fac = data.facilities[f]
        active = rules_for(rules, day, fac["district"])
        cases.append({"id": cid, "date": day, "facility": f, "district": fac["district"],
                      "private": fac["private"] == "yes", "truth": truth,
                      "evidence": evidence(data, day, f, dis),
                      "reported_at": data.reported.get((day, f)),
                      "rule_version": active.base.version,
                      "emergency": active.emergency.version if active.emergency else None})
    return cases


def features(ev: dict) -> dict:
    """Flat numbers for comparing cases in memory."""
    if ev.get("missing"):
        return {"missing": 1}
    ratios = {x: (v["ratio"] or 0) for x, v in ev["diseases"].items()}
    main = max(ratios, key=ratios.get) if ev["flagged_disease"] == "ALL" else ev["flagged_disease"]
    v = ev["diseases"][main]
    return {"ratio": ratios[main], "yesterday_ratio": v["yesterday_ratio"] or 0,
            "neighbours_raised": int(v["neighbours_raised"].split()[0]),
            "other_max_ratio": max(r for x, r in ratios.items() if x != main),
            "same_as_days_back": ev["all_counts_same_as_days_back"] or 0,
            "extra_zero": int(bool(ev["extra_zero"]))}


def flag_type(ev: dict) -> str:
    if ev.get("missing"):
        return "missing"
    return "copied_day" if ev["all_counts_same_as_days_back"] else "spike"


def confirmed(case: dict, answer, confidence, tier) -> Case:
    return Case(case_id=case["id"], case_type=flag_type(case["evidence"]), facility_id=case["facility"],
                district=case["district"], data_date=case["date"], rule_version=case["rule_version"],
                emergency=case["emergency"], evidence=features(case["evidence"]),
                answer=answer or "none", confidence=confidence or 0.0, tier=tier,
                true_cause=case["truth"], confirmed_by="officer")


# ---------- tiers: each is ask(case) -> (answer, confidence) or None ----------
def skill_tier(case):
    ev = case["evidence"]
    if ev.get("missing"):
        return ("missing_report", 1.0)
    if late_report.check(case["date"], case["reported_at"]):
        return ("late_report", 1.0)
    for skill in (typing_error, ghost_data):
        verdict = skill.check(ev)
        if verdict:
            return (verdict["answer"], 1.0)
    return None


class MemoryTier:
    """Answer with the cause of the best-matching officer-confirmed case."""
    def __init__(self, store: CaseStore):
        self.store, self.last = store, []

    def __call__(self, case):
        pool = [m for m in self.store.eligible("investigator", flag_type(case["evidence"]),
                                               case["rule_version"], case["emergency"])
                if m.data_date < case["date"]]
        self.last = retrieve(pool, features(case["evidence"]), case["facility"],
                             case["district"], case["date"])
        return (self.last[0][1].true_cause, self.last[0][0]) if self.last else None


class LLMTier:
    """The Investigator agent, shown the memory tier's best matches as examples.
    If the model cannot be reached (network error, timeout, rate limit), the tier gives no answer,
    so the case moves up to the officer and the rest of the run carries on (synopsis 5.4)."""
    def __init__(self, llm, memory: MemoryTier, full_evidence: dict):
        self.inv = Investigator(llm, allowed=INVESTIGATOR_CAUSES, guide=GUIDE)
        self.memory, self.full_evidence, self.calls, self.failures = memory, full_evidence, 0, 0

    def __call__(self, case):
        if case["evidence"].get("missing"):
            return None
        self.calls += 1
        examples = [(self.full_evidence.get(m.case_id, m.evidence), m.true_cause)
                    for _, m in self.memory.last]
        try:
            return self.inv.ask({"evidence": case["evidence"], "examples": examples,
                                 "private": case["private"]})
        except (OSError, RuntimeError):     # URLError, HTTPError, timeouts; Groq "too many retries"
            self.failures += 1
            return None


class Calibrated:
    """Wraps a tier so it returns a calibrated confidence instead of its raw one."""
    def __init__(self, tier, scaler=None):
        self.tier, self.scaler = tier, scaler

    def __call__(self, case):
        result = self.tier(case)
        if result is None:
            return None
        answer, raw = result
        return (answer, self.scaler.predict(raw) if self.scaler else raw)


# ---------- the two phases ----------
def calibrate(calib_cases, tiers: dict, store: CaseStore, min_points=10, skills=None) -> dict:
    """Every non-skill tier answers every case beside the officer; fit one scaler per tier.
    skills: an optional SkillLifecycle that learns from every officer-confirmed case."""
    seen = {name: ([], []) for name in tiers}
    for case in calib_cases:
        if skill_tier(case) is None:
            for name, tier in tiers.items():
                if case["private"] and name != "memory":
                    continue
                result = tier(case)
                if result is not None:
                    seen[name][0].append(result[1])
                    seen[name][1].append(result[0] == case["truth"])
        store.add(confirmed(case, case["truth"], 1.0, "officer"))
        if skills:
            skills.observe(case, case["truth"])
    scalers = {}
    for name, (scores, correct) in seen.items():
        if len(scores) >= min_points and 0 < sum(correct) < len(correct):
            scalers[name] = PlattScaler().fit(scores, correct)
        else:
            scalers[name] = None
        print(f"calibration {name:<10} answered {len(scores):>3}  right {sum(correct):>3}"
              f"  scaler {'fitted' if scalers[name] else 'not enough data'}")
    return scalers


def run_live(test_cases, router: Router, store: CaseStore, skills=None) -> list[dict]:
    rows, today = [], None
    for case in test_cases:
        if case["date"] != today:
            router.new_day()
            today = case["date"]
        d = router.route(case)
        automatic = d.tier != "officer"
        answer = d.answer if automatic else case["truth"]       # the officer decides
        if not automatic or d.audit:                             # only checked cases are stored
            store.add(confirmed(case, answer, d.confidence, d.tier))
            if skills:
                if d.tier == "skill" and skills.last:            # an audited skill answer
                    skills.record_audit(skills.last, d.answer == case["truth"])
                skills.observe(case, case["truth"])
        rows.append({"case_id": case["id"], "date": case["date"].isoformat(),
                     "facility_id": case["facility"], "private": case["private"],
                     "truth": case["truth"], "tier": d.tier, "answer": answer,
                     "confidence": round(d.confidence, 3), "correct": answer == case["truth"],
                     "audited": d.audit, "tried": ">".join(d.tried)})
    return rows


def summary(rows: list[dict]) -> str:
    auto = [r for r in rows if r["tier"] != "officer"]
    lines = [f"cases: {len(rows)}",
             f"answered automatically: {len(auto)} ({100 * len(auto) / len(rows):.1f}%)"]
    if auto:
        right = sum(r["correct"] for r in auto)
        lines.append(f"accuracy of automatic answers: {right}/{len(auto)} ({100 * right / len(auto):.1f}%)")
    lines.append(f"sent to officer: {len(rows) - len(auto)} ({100 * (len(rows) - len(auto)) / len(rows):.1f}%)")
    lines.append("")
    lines.append(f"{'tier':<10} {'cases':>5} {'right':>6}")
    for tier, n in Counter(r["tier"] for r in rows).most_common():
        right = sum(r["correct"] for r in rows if r["tier"] == tier)
        lines.append(f"{tier:<10} {n:>5} {right:>6}" + ("   (officer decides)" if tier == "officer" else ""))
    lines.append("")
    lines.append(f"{'true cause':<15} {'auto right':>10} {'auto wrong':>10} {'officer':>8}")
    for cause in CAUSES:
        rs = [r for r in rows if r["truth"] == cause]
        ok = sum(r["correct"] and r["tier"] != "officer" for r in rs)
        bad = sum(not r["correct"] for r in rs)
        off = sum(r["tier"] == "officer" for r in rs)
        lines.append(f"{cause:<15} {ok:>10} {bad:>10} {off:>8}")
    return "\n".join(lines)
