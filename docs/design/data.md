# GuardMind-H: data contract (synthetic test data)

All code that reads or produces test data must follow this format.
Location: data/synthetic/

## Files and columns

### facilities.csv
| Column | Type | Notes |
|---|---|---|
| facility_id | text | F001, F002, ... |
| name | text | Facility name |
| district | text | Quetta or Pishin |
| type | text | BHU or RHC |
| neighbours | text | facility_ids in the same district, separated by ; |

### daily_counts.csv
| Column | Type | Notes |
|---|---|---|
| date | date | YYYY-MM-DD; the report day |
| facility_id | text | Must exist in facilities.csv |
| disease | text | Diarrhoea, Malaria or Measles |
| count | integer | Cases that day |
| reported_at | datetime | YYYY-MM-DD HH:MM; after the report day = late |

A missing report = no rows for that facility and date.

### labels.csv (answer key, never shown to the system during a run)
| Column | Type | Notes |
|---|---|---|
| case_id | text | Unique |
| date | date | YYYY-MM-DD |
| facility_id | text | |
| disease | text | One disease, or ALL when the whole day is affected (e.g. ghost data) |
| problem | text | late_report, missing_report, ghost_data, outbreak, typing_error |
| details | text | Human-readable; may contain commas (quoted) |

### rules.csv
| Column | Type | Notes |
|---|---|---|
| version | text | R1, R2 (rule versions), E1 (emergency) |
| valid_from | date | YYYY-MM-DD |
| valid_to | date | YYYY-MM-DD; blank = still in force |
| emergency | text | yes or no |
| emergency_type | text | e.g. flood, earthquake; empty for normal rules |
| area | text | A district name, or all |
| change | text | Human-readable description |

## Current dataset (v1)
- 10 facilities, 2 districts, 3 diseases, 2026-01-01 to 2026-06-30
- Planted: 8 outbreaks, 8 ghost data, 8 typing errors, 25 late reports,
  30 missing reports (more during the flood)
- R1 -> R2 on 2026-04-01 (outbreak threshold 2.0x -> 2.5x the 14-day average)
- E1: flood emergency in Pishin, 2026-06-01 to 2026-06-15

## Known limitations (to fix in v2)
- Generated with an AI assistant, as files only; the generator script and
  seed are not in the repo yet.

## Rules
- Real BHMIS data never goes in data/synthetic/ (see data/README.md).
- Changing this format needs a new decision record.

## Rule semantics
- Exactly one normal rule version (R1, R2, ...) applies on any date.
- An emergency is layered on top of the normal rules, for its area and period only.

## Changes in synthetic data v2

- facilities.csv: new column `private` (yes/no). Cases from a private facility must never go to an LLM tier.
- labels.csv: new column `difficulty` (normal, hard, lookalike, natural_spike).
- labels.csv: new problem value `no_problem` for days that only look like a problem
  (chance copies, natural spikes). Code that reads one problem type is not affected.
- Data is now made by `guardmind/data/generate_synthetic.py` (seed 2026) and checked by
  `tests/integration/test_synthetic_data.py`. See data/synthetic/README.md.
