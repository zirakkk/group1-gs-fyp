# GuardMind-H: escalation and confidence

## The ladder
Every flagged case starts at the cheapest tier and moves up only when
confidence is too low.

| Tier | Handler | Cost | Sees |
|---|---|---|---|
| 0 | Skill (tested code) | Free | Aggregate numbers, on our server |
| 1 | Small LLM (Investigator on a small model) | Low | Aggregates or masked data only |
| 2 | Large LLM (Investigator on a large model) | Higher | Aggregates or masked data only |
| 3 | Officer (DHO or PDSRU) | Officer time | The full case |

Status: the LLM tiers are given only the aggregate numbers that `pipeline/evidence.py` builds, and
private cases never reach an LLM (tested in `tests/unit/test_investigator.py` and
`tests/unit/test_router.py`). Masking of private data: planned, not implemented.
Memory also answers as a tier between skills and the small LLM in the daily run (`pipeline/daily.py`).

## Decision rule
At each tier: confidence >= threshold -> accept; otherwise move up one tier.

Special rules:
- Cases with private data skip tiers 1-2 (skill or officer only).
- When the daily cloud budget is used up, tier 2 is skipped; cases wait or
  go to an officer.
- A random 5% of accepted answers are also sent to officers (audit sample),
  so calibration does not learn only from hard cases.

Status: the decision rule, the private-case rule, the budget and the audit sample are built and
tested (`escalation/router.py`; `tests/unit/test_router.py`, `tests/integration/test_pipeline.py`).
As built, private cases skip only the LLM tiers, so memory can also answer them. When the budget
is used up, tier 2 is skipped and the case goes on to the officer: cases waiting is planned, not
implemented.

## What confidence means
A confidence of 0.9 must mean the answer is right about 9 times in 10.
Similarity scores and LLM self-ratings (e.g. "8/10") are not probabilities.

Signals combined into confidence:
- how well the case matches stored items (memory ranking)
- whether the top matches agree
- the skill's track record
- the model's self-check (tiers 1-2)

Combining these signals: planned, not implemented. As built, each tier gives one score (skills:
a fixed 1.0; memory: its match score; LLMs: their own stated confidence), calibrated per tier.

Calibration: logistic regression (Platt scaling) fitted on cases whose true
outcome is known (planted answers in synthetic data; officer verdicts in real
use). Checked with expected calibration error (ECE) and Brier score.
Status: built and tested (`escalation/calibration.py`; `tests/unit/test_calibration.py`).

## Threshold
Not a fixed guess. Chosen on validation data as the lowest confidence at
which accepted answers stay within an agreed error rate (starting target:
at most 5% wrong).

Status: `choose_threshold()` is built and unit-tested (`tests/unit/test_calibration.py`), but no
script calls it. As run, the threshold is fixed by hand (0.95 by default).

## Recalibration
Repeated when the model changes, when a rule version changes, and when an
emergency mode starts. Until enough verdicts exist (cold start), the
threshold is strict, so more cases go to officers.

Status: planned, not implemented. Calibration runs once, on the calibration period.

## Lessons from the G-Memory baseline
| What went wrong in G-Memory | Escalation answer |
|---|---|
| Used a 2/10 example anyway | Low confidence means escalate, never use anyway |
| No confidence at all | Calibrated probability, checked against outcomes |
| Memory always cost more | Skills answer at zero cost; LLMs only when needed |
