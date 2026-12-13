# GuardMind-H: daily workflow

## One day, step by step
| Step | What happens | Done by | Status |
|---|---|---|---|
| 1. Pull | Yesterday's daily counts come in from DHIS2 (read-only) into the raw data store | Code | Planned, not implemented (data is read from CSV files) |
| 2. Mode check | The rule registry decides which rule version applies to each area today (normal or emergency) | Code | Built and tested (`tests/unit/test_rule_registry.py`) |
| 3. Flag | Missing reports, and counts far from a facility's normal level, are flagged | Code | Built and tested (`tests/unit/test_flagger.py`) |
| 4. Prepare evidence | For each flagged case: history, neighbours' counts, reporting times, as aggregates only | Code | Built and tested (`pipeline/evidence.py`; re-computed and checked in `tests/unit/test_verifier.py`) |
| 5. Escalate | Skill -> Investigator (small LLM) -> Investigator (large LLM) -> officer, stopping once confidence is high enough | Router (code) + Investigator | Built and tested (`tests/unit/test_router.py`, `tests/integration/test_pipeline.py`); memory also answers, between skills and the small LLM |
| 6. Verify | Every number in each answer is re-checked against the raw data | Code (verifier) | Built and tested (`tests/unit/test_verifier.py`) |
| 7. Report | Alert written in English and Urdu with placeholders; code fills in real numbers | Reporter + code | Built and tested (`tests/unit/test_reporter.py`) |
| 8. Deliver | Dashboard and WhatsApp; possible outbreaks the same day | Code | Dashboard: built and tested (`tests/integration/test_dashboard.py`). WhatsApp: planned, not implemented |
| 9. Officer verdicts | Officers mark each alert correct, wrong, or other cause | Officers | Planned, not implemented (experiments use the answer key in place of officers) |
| 10. Learn | Confirmed cases go into the case store; 3 confirmed cases with one pattern -> Skill writer drafts a skill -> tests -> shadow -> active | Code + Skill writer | Case store: built and tested. The skill writer runs only as an experiment (`experiments/skill_writer_run.py`), not inside the daily run; shadow -> active is unit-tested in the skill store but not run |
| 11. Record | Every read, write and model call goes into the audit log | Code | Planned, not implemented |

Agents appear in only 3 of 11 steps (5, 7, 10). Everything else is code.

## Other schedules
- Weekly and monthly: summaries of data errors, as BHMIS requested.
- Monthly: checks on monthly indicators and approval recommendations for the provincial team.

Status: planned, not implemented.

## When something fails
| Failure | Behaviour | Status |
|---|---|---|
| LLM service unreachable | Skills keep working; other cases wait in a queue | Planned, not implemented (a connection error stops the run) |
| DHIS2 unreachable | Dashboard marks data as stale; retries later | Planned, not implemented (no DHIS2 pull yet) |
| WhatsApp down | Alerts stay on the dashboard | Planned, not implemented (no WhatsApp step yet) |
| Daily cloud budget used up | Tier 2 skipped; cases wait or go to an officer | Tier 2 skipped: built and tested (`tests/unit/test_router.py`); the case goes on to the officer. Waiting: planned, not implemented |
