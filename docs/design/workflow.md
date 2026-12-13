# GuardMind-H: daily workflow

## One day, step by step
| Step | What happens | Done by |
|---|---|---|
| 1. Pull | Yesterday's daily counts come in from DHIS2 (read-only) into the raw data store | Code |
| 2. Mode check | The rule registry decides which rule version applies to each area today (normal or emergency) | Code |
| 3. Flag | Missing reports, and counts far from a facility's normal level, are flagged | Code |
| 4. Prepare evidence | For each flagged case: history, neighbours' counts, reporting times, as aggregates only | Code |
| 5. Escalate | Skill -> Investigator (small LLM) -> Investigator (large LLM) -> officer, stopping once confidence is high enough | Router (code) + Investigator |
| 6. Verify | Every number in each answer is re-checked against the raw data | Code (verifier) |
| 7. Report | Alert written in English and Urdu with placeholders; code fills in real numbers | Reporter + code |
| 8. Deliver | Dashboard and WhatsApp; possible outbreaks the same day | Code |
| 9. Officer verdicts | Officers mark each alert correct, wrong, or other cause | Officers |
| 10. Learn | Confirmed cases go into the case store; 3 confirmed cases with one pattern -> Skill writer drafts a skill -> tests -> shadow -> active | Code + Skill writer |
| 11. Record | Every read, write and model call goes into the audit log | Code |

Agents appear in only 3 of 11 steps (5, 7, 10). Everything else is code.

## Other schedules
- Weekly and monthly: summaries of data errors, as BHMIS requested.
- Monthly: checks on monthly indicators and approval recommendations for the provincial team.

## When something fails
| Failure | Behaviour |
|---|---|
| LLM service unreachable | Skills keep working; other cases wait in a queue |
| DHIS2 unreachable | Dashboard marks data as stale; retries later |
| WhatsApp down | Alerts stay on the dashboard |
| Daily cloud budget used up | Tier 2 skipped; cases wait or go to an officer |
