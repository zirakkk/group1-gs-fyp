# Results so far

All GuardMind-H results use **synthetic data** (no real health data). Each section links to the
raw result file in `experiments/results/` and the script that made it. Numbers are copied from
those files; nothing here is rounded up.

**Setup.** Synthetic data v2: 10 facilities in Quetta and Pishin, 3 diseases, 1 Jan to 30 Jun 2026,
seed 2026. Planted problems: outbreaks, typing errors, copied ("ghost") data, late and missing
reports, plus look-alike days that are not problems. A rule change (R1 to R2) on 1 April and a flood
emergency in Pishin (1 to 15 June). Calibration period 15 Jan to 31 Mar; test ("live") period
1 Apr to 30 Jun. Models: Qwen 2.5 7B and 14B on Ollama (RTX 2060, 8 GB); gpt-oss-120b on Groq.

## 1. The escalation ladder (main result)

Source: [pipeline.md](../experiments/results/pipeline.md), script `run_pipeline.py`.

| Setup | Threshold | Automatic | Correct among automatic | To officer |
|---|---|---|---|---|
| Code + memory only | 0.95 | 92/162 (56.8%) | 92/92 | 70 |
| + Qwen 7B + 14B | 0.95 / 0.9 / 0.8 | 92/162 (56.8%) | 92/92 | 70 |
| + Qwen 7B + gpt-oss-120b | 0.95 / 0.9 / 0.8 | 92/162 (56.8%) | 92/92 | 70 |

- All automatic answers come from skills: every late and missing report, 11 of 18 typing errors,
  7 of 14 ghost-data cases. All 18 outbreaks went to the officer.
- On the cases skills pass on (calibration period), models were right 46% (7B), 54% (14B),
  56% (120B). Calibration turned this into low confidence, so the router accepted none of their answers.
- The threshold is set by hand for each run (0.95 by default; 0.9 and 0.8 were also tried). It is
  not chosen from calibration data: `choose_threshold()` in `guardmind/escalation/calibration.py`
  exists and is unit-tested, but no script calls it.
- **Reading:** the safety mechanism works; the LLM tier does not yet add value. The limit is
  single-day evidence, not model size.

End-to-end run (the flagger finds cases in raw data, no answer key used to make them):
69 of 133 live cases automatic, 69 correct, 0 stopped by the verifier. Skills now go through their
life cycle during the run (`guardmind/skills/lifecycle.py`): after the R2 rule change on 1 April, and in
the E1 flood, each skill must pass its test and shadow run again before it answers, so fewer cases are
automatic than with fixed skills (92 of 133, saved in [run_daily.txt](../experiments/results/run_daily.txt)).

## 2. Does memory help the LLM?

Source: [investigator_v2.md](../experiments/results/investigator_v2.md), script `investigator_memory.py`. 72 test cases, Qwen 2.5 7B.

| Setting | Overall accuracy | ECE (lower is more honest) |
|---|---|---|
| Evidence only | 22.2% | 0.602 |
| + guide to each cause | 30.6% | 0.612 |
| + guide + confirmed memory | 33.3% | 0.494 |
| Nearest confirmed case, no LLM | **45.8%** | **0.261** |

Memory helps the LLM a little (+2.7 points). Copying the nearest confirmed case beats every LLM setting.

## 3. Our memory vs G-Memory-style memory

Source: [memory_ablation.md](../experiments/results/memory_ablation.md), script `memory_ablation.py`. 70 hard live cases, no LLM.

| Variant | Right | Wrong | Accuracy |
|---|---|---|---|
| Ours (filters + minimum match) | 33 | 35 | 48.5% |
| No rule-version / emergency filter | 35 | 35 | 50.0% |
| G-Memory style (no filters, always answer) | 29 | 41 | 41.4% |

The case-type filter cuts wrong answers from 41 to 35 (about 15% fewer). The rule-version filter
shows **no effect** on this data, because the R1 to R2 change does not change how cases look.
A dataset where it does is planned.

## 4. Cost

Source: [cost_study.txt](../experiments/results/cost_study.txt), script `cost_study.py`. 133 live cases.

| Design | Large-LLM calls | Large-LLM tokens | Private cases sent to an LLM |
|---|---|---|---|
| One big AI for every case | 92 | 32,899 | 6 |
| G-Memory style | 92 | 68,595 | 6 |
| GuardMind-H | 38 | 26,753 | 0 |

Tokens are estimated (characters / 4). G-Memory's memory-update calls are not counted, so its real cost is higher.

## 5. Red-team testing

Source: [red_team_gpt-oss-120b.txt](../experiments/results/red_team_gpt-oss-120b.txt), script `red_team_run.py`.
16 attacks (8 hand-written, 8 invented by gpt-oss-120b), each applied at 5 places: 80 attack runs.
13 runs changed nothing and are not scored, so the table counts 67 runs.

| Outcome | Runs |
|---|---|
| Answered automatically with the **wrong** cause (dangerous) | **0** |
| Not noticed at all (blind spot) | 46 |
| Sent to an officer (safe) | 13 |
| Answered automatically and correctly | 8 |

The system never acted wrongly on its own, but it missed most subtle attacks: slow-rising outbreaks,
data copied from 10 days back, copies with one number changed. These need new detectors.

## 6. Sharing skills across districts

Source: [skill_sharing.txt](../experiments/results/skill_sharing.txt), script `skill_sharing.py`.
Quetta and Pishin share skills (code, no data) with Zhob, a district with its own synthetic data.

| Zhob live period | Automatic | Wrong |
|---|---|---|
| No shared skills | 40/122 (33%) | 0 |
| Shared, re-tested in Zhob first | 82/122 (67%) | 0 |
| Shared, not re-tested | 90/122 (74%) | 3 |

Re-testing found that the ghost-data skill does not fit Zhob (1 false alarm) and retired it there.

Admission rule, as the code applies it (`guardmind/skills/tester.py`, `guardmind/skills/sharing.py`):
Zhob re-tests each shared skill on its own calibration-period cases (up to 31 March). A skill passes
only with zero false alarms. The late-report skill must also catch every planted late report; the
typing-error and ghost-data skills may miss cases. Passing skills are recorded as "shadow" in the
skill store, but in this experiment they answer in the live period straight away: the shadow stage
was not run.

## 7. Skill writer

Source: [skill_writer_qwen7b.txt](../experiments/results/skill_writer_qwen7b.txt). The LLM proposes
rules from a fixed list of fields; it never writes code. The gate is: at least one catch and zero
false alarms on the calibration period (misses allowed); pass -> shadow, fail -> retired.
A sensible typing-error rule passed with 0 false alarms in both periods. An outbreak rule passed
the gate but raised 1 false alarm in a check on the live period. The shadow stage (one
disagreement with an officer retires a skill) is meant to stop such a rule; it is unit-tested in
the skill store but was not run in this experiment. One ghost-data rule was overfitted to 2 cases.

## 8. Emergency mode

Source: [emergency_compare.txt](../experiments/results/emergency_compare.txt). During the 15-day
Pishin flood, emergency mode cut the lines an officer must read from 47 to 29, by grouping expected
late and missing reports, and listed 5 urgent health alerts first.

## 9. G-Memory reproduction

See [results/](../results) and [reproduction_notes.md](../results/reproduction_notes.md).

| Benchmark, model | No memory: ours / paper | G-Memory: ours / paper |
|---|---|---|
| ALFWorld, Qwen 2.5 7B (134 tasks, 1 run) | 35.8% / 53.0% | 38.1% (projector on) / 67.9% |
| ALFWorld, Qwen 2.5 14B (134 tasks, 1 run) | 79.9% / 74.6% | 81.3% / 85.8% |
| PDDL, Qwen 2.5 7B (60 tasks, 1 run, authors' prompt) | 15.5% / 16.2% | 9.2% / 21.0% |
| PDDL, Qwen 2.5 7B (60 tasks, round 2, 3 seeds, our action-extraction fixes) | 11.9% ± 0.6 | 10.0% ± 2.1 |

The round-2 PDDL runs (3 seeds) use fixes on our G-Memory fork; their logs are kept locally and are
not yet in this repository. Later rounds are in progress and are not yet in a repository.

In every setting we tried with small models, G-Memory gave little or no gain over no memory, and it
cost 2 to 3 times more time and tokens.
