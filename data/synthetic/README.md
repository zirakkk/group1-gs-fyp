# GuardMind-H synthetic test data v2 (Balochistan, DHIS2-style daily data)

All data here is **synthetic**. Facility names are made up. Normal levels, thresholds
and error patterns are assumptions, not real BHMIS figures.

**Made by:** `python -m guardmind.data.generate_synthetic --out data/synthetic` (seed 2026).
The same seed always gives the same files. Checked by `tests/integration/test_synthetic_data.py`.
**Period:** 2026-01-01 to 2026-06-30. **Facilities:** 10 (6 Quetta, 4 Pishin). **Diseases:** Diarrhoea, Malaria, Measles.

## Files

1. **facilities.csv**: facility_id, name, district, type (BHU/RHC), neighbours (`;`-separated, same district),
   private (`yes` = this facility's cases must never be sent to an LLM; F005 only).
2. **daily_counts.csv**: date, facility_id, disease, count, reported_at. One row per facility, disease and day,
   except missing reports (rows absent). All 3 rows of a facility-day share one reported_at.
3. **labels.csv**: the answer key, never shown to the system: case_id, date, facility_id, disease, problem, details, difficulty.
4. **rules.csv**: rule versions R1, R2 and the E1 flood overlay (unchanged from v1).

## How the counts are made

- Each facility has a fixed normal daily level per disease (RHC higher than BHU), same as v1.
- Daily count = Poisson around that level; Fridays x0.6.
- Normal reports arrive the same afternoon (13:00-17:59); late reports 1-2 days later (08:00-16:59).

## Planted problems

| problem | normal | hard | in E1 flood | total |
|---|---|---|---|---|
| outbreak | 26 | 4 | 1 | 31 |
| typing_error | 25 | 5 | 2 | 32 |
| ghost_data | 25 | 5 | 2 | 32 |
| late_report | 30 | - | 15 | 45 |
| missing_report | 30 | - | 18 | 48 |

Hard cases:
- **outbreak**: mild x2.2 with one neighbour, two in March (alerts under R1, 2.0x) and two in April (no alert under R2, 2.5x).
- **typing_error**: digits swapped (e.g. 13 recorded as 31) instead of an extra zero.
- **ghost_data**: small counts, so a chance match is quite likely (chance about 0.006).

## Days that only look like a problem (problem = no_problem)

- **lookalike** (19): all 3 counts equal a day in the previous week by pure chance. Not copied.
- **natural_spike** (35): a count of 2.5x its 14-day average or more, from random variation only.

These are labelled so that false alarms can be counted fairly.

## Rules of the answer key

- Nothing is planted before 2026-01-15 (14-day warm-up for averages).
- late_report, missing_report, ghost_data and lookalike are whole-day problems: disease = ALL.
- outbreak: one row per episode. date = first day, facility_id = main facility; details give the end date
  and the neighbours also raised (x1.8-2.4) on the same days. A flag on any of these facility-days is part of the outbreak.
- ghost_data and lookalike details give the chance of such a match. Real copies are below 0.002 except the hard ones.
- No two planted spikes of the same disease at one facility are within 14 days of each other.
- One planted problem per facility-day at most. A no_problem natural_spike may share a day with a planted
  problem in a different disease.
- Flood rows start with "E1 flood Pishin". Inside the flood, about 35% of other Pishin facility-days are missing and 35% late.

## Changes from v1

v1 (seed 4217, 79 labels) is in git history. v2 fixes: an outbreak on day 2 with no history to compare against,
32 unlabelled chance look-alikes, 60 unlabelled natural spikes, only 8 cases per type, and no
outbreak, typing or ghost cases inside the flood.

## Assumptions to state in the report

Normal levels, the Friday factor, outbreak sizes, error rates and the R1/R2 thresholds are invented.
Flood effects are on reporting only; disease counts do not change during E1 (except the planted outbreak).
