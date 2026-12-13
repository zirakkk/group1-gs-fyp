# Investigator live test: Qwen 2.5 7B on synthetic data v1

32 cases: 8 outbreak, 8 typing error, 8 ghost data (planted), 8 normal days.
Evidence is numbers only; no memory examples. Temperature 0, JSON output.

| Type | Run 1 (evidence only) | Run 2 (+ guide) |
|---|---|---|
| Outbreak | 8/8 | 8/8 |
| No problem | 1/8 | 7/8 |
| Typing error | 0/8 | 0/8 |
| Ghost data | 0/8 | 0/8 |
| Overall | 28.1% | 46.9% |
| ECE of raw confidence | 0.542 | 0.453 |

Run 2 adds a short description of what each cause looks like (GUIDE in investigator_live.py).

## Findings

- Run 1 answered "outbreak" for 31 of 32 cases.
- The guide fixed over-alarming on normal days (1/8 to 7/8).
- Typing errors (ratio 10-13, no neighbours raised) and ghost data
  (all counts copied from an earlier day) were still missed in both runs.
  Ghost days were called "no_problem" with 0.95 confidence.
- Raw confidence is not honest (ECE 0.45-0.54), so the router must use calibrated confidence.
- Exact patterns (typing error, ghost data) should be code skills, not LLM answers.
  A ghost-data skill needs data v2 first: v1 has 32 normal days that match an earlier day by chance.

Raw results: investigator_live_qwen2.5-7b.csv, investigator_live_qwen2.5-7b_guide.csv
