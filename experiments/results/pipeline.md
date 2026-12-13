# Daily pipeline on synthetic data v2

Calibration period 15 Jan - 31 Mar (108 cases); live period 1 Apr - 30 Jun (162 cases).
Ladder: skills -> memory -> Qwen 2.5 7B -> Qwen 2.5 14B -> officer. One Platt scaler per tier.
Audit 5%. Only officer-handled and audited cases enter memory.

## Live results

| Setup | Threshold | Automatic | Accuracy of automatic | To officer |
|---|---|---|---|---|
| Code + memory only | 0.95 | 92/162 (56.8%) | 92/92 (100%) | 70 |
| + Qwen 7B | 0.95 | 92/162 (56.8%) | 92/92 (100%) | 70 |
| + Qwen 7B + 14B | 0.95 | 92/162 (56.8%) | 92/92 (100%) | 70 |
| + Qwen 7B + 14B | 0.9 | 92/162 (56.8%) | 92/92 (100%) | 70 |
| + Qwen 7B + 14B | 0.8 | 92/162 (56.8%) | 92/92 (100%) | 70 |

All automatic answers come from skills: every late (33) and missing (41) report,
11 of 18 typing errors and 7 of 14 ghost-data cases.

## Calibration period: how often each tier was right on the cases skills passed on

| Tier | Right | Accuracy |
|---|---|---|
| Memory (nearest confirmed case) | 40/70 | 57% |
| Qwen 2.5 7B | 31/68 | 46% |
| Qwen 2.5 14B | 37/68 | 54% |

## Findings

- Skills answer 56.8% of cases with no errors and no LLM call.
- On the remaining hard cases, the local LLMs are right only about half the time.
  Calibration turns this into low confidence, so the router accepts none of their answers,
  even at threshold 0.8. Without calibration, about half of these 70 answers would have been wrong.
- Rule-version filter: memory from R1 (Jan-Mar) is hidden after the switch to R2 on 1 April,
  so early-April cases start with empty memory ("rule-change cold start").
- Next: a stronger large model (cloud tier, gpt-oss-120b) and richer multi-day evidence,
  to test whether the LLM tier can take cases off the officer.

## Cloud large model (gpt-oss-120b on Groq)

| Large model | Right on hard calibration cases | Live result (thresholds 0.95, 0.9, 0.8) |
|---|---|---|
| Qwen 2.5 14B | 37/68 (54%) | 92/162 automatic, 100% correct |
| gpt-oss-120b | 38/68 (56%) | 92/162 automatic, 100% correct |

gpt-oss-120b is 10 points better than 7B but only 2 points better than 14B (7B 46%, 14B 54%, 120B 56%).
Accuracy levels off near 55%, so the limit is the evidence, not model size: from a single day of
numbers, an outbreak's first day and a random spike look alike. Next: multi-day evidence.
