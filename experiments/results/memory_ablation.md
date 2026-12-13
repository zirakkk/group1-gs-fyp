# Memory ablation: filtered memory vs G-Memory-style memory

Memory alone (no LLM) answers each of the 70 hard live cases (1 Apr - 30 Jun, the cases skills
pass on) with the cause of the best-matching officer-confirmed case. Memory is built in date order.

| Variant | Answered | Right | Wrong | Accuracy |
|---|---|---|---|---|
| Ours: flag-type, rule-version and emergency filters + minimum match 0.6 | 68 | 33 | 35 | 48.5% |
| No minimum-match rule | 68 | 33 | 35 | 48.5% |
| No rule-version / emergency filter | 70 | 35 | 35 | 50.0% |
| G-Memory style: no filters, always answer | 70 | 29 | 41 | 41.4% |

## Findings

- The flag-type filter matters: without filters, memory gives 41 wrong answers against 35 (17% more errors).
- The rule-version filter shows no effect on data v2. Here R1 -> R2 only moves the outbreak alert
  threshold; it does not change what a typing error, ghost day or outbreak looks like, so older
  memory is not misleading. A proper test needs data where a rule change alters how cases look (data v3).
- The minimum-match rule never triggers: the best match always scores 0.67-0.85. The score also does
  not separate right from wrong matches (accuracy stays about 50% at cut-offs from 0.6 to 0.8),
  because place, recency and track record say nothing about the kind of problem.
- Extra check (not used to change settings, to avoid tuning on live data): raising the relevance
  weight from 0.25 to 1.0 lifts top-1 accuracy only from 49% to 56%, and to 65% (15/23) on matches
  scoring 0.9 or more. The limit is single-day evidence: one day of numbers cannot tell an outbreak
  from a random spike.
- This supports the pipeline result: calibration correctly gives memory low trust.
