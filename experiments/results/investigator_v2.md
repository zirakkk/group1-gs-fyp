# Investigator on synthetic data v2: Runs 1-3 and memory baseline

Test set: 72 cases from 1 April to 30 June (16 outbreak, 16 typing error, 13 ghost data,
27 no_problem: chance look-alikes, natural spikes and 15 normal days). Private facility left out.
Model: Qwen 2.5 7B (Ollama, temperature 0, JSON). Memory is built in date order: a case only sees
officer-confirmed cases from earlier dates that pass the hard filters (role, flag type, rule version,
emergency mode) and the minimum-match rule (score 0.6).

| Setting | Outbreak | Typing | Ghost | No problem | Overall | ECE |
|---|---|---|---|---|---|---|
| Run 1: evidence only | 16/16 | 0/16 | 0/13 | 0/27 | 22.2% | 0.602 |
| Run 2: + guide | 14/16 | 1/16 | 0/13 | 7/27 | 30.6% | 0.612 |
| Run 3: + guide + memory | 14/16 | 0/16 | 5/13 | 5/27 | 33.3% | 0.494 |
| Nearest confirmed case (no LLM) | 5/16 | 7/16 | 7/13 | 14/27 | 45.8% | 0.261 |

66 of 72 cases received memory examples.

## Findings

- Memory helps the LLM only a little (+2.7 points; ghost data 0 to 5). This matches the 14B
  G-Memory baseline on ALFWorld, where memory added 2 tasks over no memory.
- Copying the cause of the best-matching confirmed case, with no LLM at all, beats every LLM
  setting (45.8%) and its confidence is much more honest (ECE 0.26 vs 0.49-0.61).
- Qwen 7B mostly ignores the examples: typing errors 0/16 with memory, against 7/16 for the
  nearest-case baseline that uses the same examples.
- v2 is harder than v1 (Run 2: 46.9% on v1, 30.6% on v2) because no_problem now includes chance
  look-alikes and natural spikes.
- Design consequence: order the tiers as code skills (exact patterns), then confirmed memory,
  then the LLM for what is left, then the officer.

Raw results: v2_evidence_*.csv, v2_guide_*.csv, v2_memory_*.csv, v2_nearest_*.csv
