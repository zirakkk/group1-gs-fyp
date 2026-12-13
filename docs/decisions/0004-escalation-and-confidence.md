# 0004: Escalation and confidence

Date: 2026-11-30
Author: Gul Zareen

## Decision
- Four tiers: skill -> small LLM -> large LLM -> officer.
- Move up only when calibrated confidence is below the threshold.
- Private-data cases skip the LLM tiers; daily budget caps tier 2;
  5% of accepted answers are audited by officers.
- Confidence is calibrated (Platt scaling) against known outcomes; the
  threshold is chosen from data to keep accepted answers within a target
  error rate.

## Why
- Most daily cases should be cheap to handle; only hard ones need an LLM
  or an officer.
- G-Memory had no confidence and used an example it rated 2/10. A
  calibrated confidence makes "how sure are we?" a measurable number.
- The audit sample prevents calibration from being biased towards hard cases.

## Alternatives considered
- Fixed thresholds (e.g. 0.8): rejected, they mean nothing unless the
  confidence is calibrated.
- Always using the large model: rejected, too costly and exceeds the free
  daily limit.

## Consequences
- guardmind/escalation/ implements the router, calibration and threshold.
- Every case records which tier answered, for cost and accuracy analysis.
