# 0005: Daily workflow

Date: 2026-11-30
Author: Gul Zareen

## Decision
- Eleven daily steps: pull, mode check, flag, prepare evidence, escalate,
  verify, report, deliver, officer verdicts, learn, record.
- Agents act only in escalation (Investigator), reporting (Reporter) and
  learning (Skill writer).
- The system degrades gracefully when the LLM service, DHIS2 or WhatsApp
  is unreachable.

## Why
- Most of the daily work is exact and repeatable, so it is code: cheap,
  fast and testable.
- Officer verdicts close the loop: they feed the case store, skill learning
  and calibration.
- Connectivity in Balochistan is unreliable, so every step must have a safe
  fallback.

## Consequences
- guardmind/pipeline/ runs these steps in order.
- Each step can be tested on its own with synthetic data.
