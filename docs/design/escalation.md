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

## Decision rule
At each tier: confidence >= threshold -> accept; otherwise move up one tier.

Special rules:
- Cases with private data skip tiers 1-2 (skill or officer only).
- When the daily cloud budget is used up, tier 2 is skipped; cases wait or
  go to an officer.
- A random 5% of accepted answers are also sent to officers (audit sample),
  so calibration does not learn only from hard cases.

## What confidence means
A confidence of 0.9 must mean the answer is right about 9 times in 10.
Similarity scores and LLM self-ratings (e.g. "8/10") are not probabilities.

Signals combined into confidence:
- how well the case matches stored items (memory ranking)
- whether the top matches agree
- the skill's track record
- the model's self-check (tiers 1-2)

Calibration: logistic regression (Platt scaling) fitted on cases whose true
outcome is known (planted answers in synthetic data; officer verdicts in real
use). Checked with expected calibration error (ECE) and Brier score.

## Threshold
Not a fixed guess. Chosen on validation data as the lowest confidence at
which accepted answers stay within an agreed error rate (starting target:
at most 5% wrong).

## Recalibration
Repeated when the model changes, when a rule version changes, and when an
emergency mode starts. Until enough verdicts exist (cold start), the
threshold is strict, so more cases go to officers.

## Lessons from the G-Memory baseline
| What went wrong in G-Memory | Escalation answer |
|---|---|
| Used a 2/10 example anyway | Low confidence means escalate, never use anyway |
| No confidence at all | Calibrated probability, checked against outcomes |
| Memory always cost more | Skills answer at zero cost; LLMs only when needed |
