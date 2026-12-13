# GuardMind-H

**When should an AI agent act on its own, and when should it hand a case to a person?**

GuardMind-H is a multi-agent system that checks daily health-facility reports in Balochistan,
Pakistan. Every flagged case starts at the cheapest, safest handler and moves up a ladder
(tested code skill, small LLM, large LLM, health officer) only when a **calibrated** confidence
is too low. Answers the system cannot back up go to a human. Lessons confirmed by officers are
turned into small, tested pieces of code, so the same problem never needs a model call again.

Final Year Project, Department of Computer Sciences, NUST Balochistan Campus (National
University of Sciences and Technology).
Team: Gul Zareen, Muhammad Shees · Supervisor: Dr Zirak Khan · Co-supervisor: Mr Daniyal

> All data in this repository is synthetic. No real patient or facility data is used.

---

## Contents

1. [The problem](#1-the-problem)
2. [How the system works](#2-how-the-system-works)
3. [How escalation and oversight work](#3-how-escalation-and-oversight-work)
4. [Results so far](#4-results-so-far)
5. [The G-Memory reproduction (a negative result)](#5-the-g-memory-reproduction-a-negative-result)
6. [How to run it](#6-how-to-run-it)
7. [Repository map](#7-repository-map)
8. [Limits and next steps](#8-limits-and-next-steps)

---

## 1. The problem

The Balochistan Health Management Information System (BHMIS) collects daily disease counts
from more than 1,660 health facilities through DHIS2. Validation rules raise flags, but for each
flag a person still has to decide: is this a **late report**, a **typing error**, **copied
("ghost") data**, a **real outbreak**, or nothing at all? The same kinds of flag come back week
after week.

An LLM agent could help, but three things make it risky:

- **Mistakes matter.** A typing error looks like an outbreak; a late report looks like a drop in disease.
- **Rules change.** Thresholds are revised and emergencies (floods, epidemics) change what "normal" means.
  Something learned last year can be wrong today.
- **Privacy and cost.** Private data must not leave the department's server, and cloud models have daily limits.

Agent memory systems such as G-Memory (NeurIPS 2025) store past experience as text and retrieve
similar items. The model must still be called every time, the stored text has no date or rule
version, and there is no measure of how far to trust it. We tested this directly (section 5).

**Our question:** can a team of agents turn confirmed experience into something cheaper than a
model call and safe to reuse, and know when it is *not* sure enough to act alone?

## 2. How the system works

A job becomes an agent only if it needs judgement. Anything an exact rule can do is plain code:
cheaper, faster, and it cannot make things up.

```mermaid
flowchart TD
    A[Daily DHIS2 counts] --> B[Rule registry: normal or emergency rules today?]
    B --> C[Flagger: missing, late or unusual counts]
    C --> D[Evidence builder: history, neighbours, report times]
    D --> T0
    subgraph LADDER [Escalation ladder: move up only when calibrated confidence is too low]
        direction LR
        T0[Tier 0<br/>tested code skill] -->|not sure| T1[Tier 1<br/>confirmed-case memory]
        T1 -->|not sure| T2[Tier 2<br/>Investigator agent<br/>small LLM]
        T2 -->|not sure| T3[Tier 3<br/>Investigator agent<br/>large LLM]
        T3 -->|not sure| T4[Tier 4<br/>health officer]
    end
    LADDER -->|accepted answer| V[Verifier: every number re-checked against source data]
    V --> R[Reporter agent: English and Urdu alert, numbers filled in by code]
    R --> DB[Dashboard and daily report]
    T4 -->|verdicts, plus 5% audit of automatic answers| CS[(Case store: officer-confirmed cases only)]
    CS -->|3 or more cases with one pattern| SW[Skill writer agent]
    SW -->|draft, tests, shadow period| T0
```

| Part | Type | Code |
|---|---|---|
| Flagger, evidence builder, verifier, emergency switch | Code | [`guardmind/pipeline/`](guardmind/pipeline) |
| Rule registry (rule versions, emergencies) | Code | [`guardmind/rules/`](guardmind/rules) |
| Escalation router and calibration | Code | [`guardmind/escalation/`](guardmind/escalation) |
| Case store and filtered retrieval | Code | [`guardmind/memory/`](guardmind/memory) |
| Skills (late report, typing error, ghost data), skill tests, sharing across districts | Code | [`guardmind/skills/`](guardmind/skills) |
| Investigator, Skill writer, Reporter | LLM agents | [`guardmind/agents/`](guardmind/agents) |
| Red-team (testing only) | LLM agent | [`guardmind/agents/red_team.py`](guardmind/agents/red_team.py) |

Agents appear in only 3 of the 11 daily steps. The full day, step by step, is in
[`docs/design/workflow.md`](docs/design/workflow.md).

## 3. How escalation and oversight work

**The ladder.** Each case starts at the cheapest tier. At every tier the router asks one
question: *is the calibrated confidence at or above the threshold?* If yes, accept. If not, move
up one tier. The last tier is always a human officer.

**Confidence means something.** Raw LLM self-ratings ("9/10") and similarity scores are not
probabilities. Each tier has its own calibrator (Platt scaling) fitted on cases whose true answer
is known, and is checked with expected calibration error (ECE). A confidence of 0.95 should be
right about 95 times in 100. The threshold is chosen on calibration data, not guessed.

**Oversight rules built into the router** ([`guardmind/escalation/router.py`](guardmind/escalation/router.py)):

| Rule | Why |
|---|---|
| Cases from private facilities skip the LLM tiers (skill or officer only) | Private data never leaves the server |
| Daily budget caps large-model calls; when used up, cases wait or go to an officer | Cost stays bounded |
| A random 5% of automatic answers also go to an officer (audit sample) | Calibration does not learn only from hard cases; silent errors get caught |
| Only officer-confirmed cases enter memory | The system never learns from its own unchecked answers |
| Memory is filtered by case type, rule version and emergency mode | Old lessons are not used under new rules |
| A new skill must reproduce every past officer decision, then run in shadow mode, before it is trusted | Learned code is tested before it acts |
| The Reporter writes wording with placeholders; code fills in every number | The LLM cannot invent a number |

Design records with the reasons for each choice: [`docs/decisions/`](docs/decisions).

## 4. Results so far

Synthetic data v2: 10 facilities, 2 districts, 3 diseases, January to June 2026, with planted
problems and look-alikes. Calibration period 15 Jan to 31 Mar; test ("live") period 1 Apr to 30 Jun.
Local models: Qwen 2.5 7B and 14B (Ollama, RTX 2060 8 GB); cloud model: gpt-oss-120b (Groq).

| Finding | Number | Source |
|---|---|---|
| Cases answered automatically | **92 of 162 (56.8%)**, all by skills | [pipeline.md](experiments/results/pipeline.md) |
| Errors among automatic answers | **0 of 92** | same |
| Cases sent to an officer | 70 of 162 | same |
| LLM accuracy on the hard cases skills pass on | 7B 46%, 14B 54%, 120B 56% | same |
| LLM answers the router accepted | **0**, at thresholds 0.95, 0.9 and 0.8 | same |
| Large-model calls vs "one big AI" baseline | 38 vs 92 (and 0 private cases sent vs 6) | [cost_study.txt](experiments/results/cost_study.txt) |
| Red-team attacks answered wrongly on autopilot | **0 of 67** that changed the data | [red_team_gpt-oss-120b.txt](experiments/results/red_team_gpt-oss-120b.txt) |
| Red-team attacks not noticed at all | 46 of 67 (blind spots) | same |
| Skills shared to a new district (Zhob), re-tested first | automatic 33% → 67%, 0 wrong | [skill_sharing.txt](experiments/results/skill_sharing.txt) |
| Same skills shared **without** re-testing | 74% automatic but 3 wrong | same |

**What this means, honestly:**

- The safety part works: calibration correctly gave low trust to LLM answers that were right only
  about half the time, so none of them reached a user unchecked. Without calibration about half of
  those 70 answers would have been wrong.
- The LLM tier does not yet earn its place. A model 17 times larger is only 2 points better. From one
  day of numbers, the first day of an outbreak and a random spike look the same, so the limit is the
  evidence, not the model. Multi-day evidence is the next step.
- Copying the answer of the nearest confirmed case (no LLM) beat every LLM setting (45.8% vs 33.3%)
  and had much more honest confidence (ECE 0.26 vs 0.49 to 0.61). See
  [investigator_v2.md](experiments/results/investigator_v2.md).
- The red team found real blind spots (slow-rising outbreaks, copies from 10 days back). The system
  stayed safe on them by not acting, but it did not notice them.

A full results page with every experiment is in [`docs/results.md`](docs/results.md).

## 5. The G-Memory reproduction (a negative result)

Before building our own system we reproduced G-Memory (Zhang et al., NeurIPS 2025) on our own
hardware. It mostly did **not** reproduce for small models, and the reasons shaped our design.

| Benchmark, model | No memory (ours / paper) | G-Memory (ours / paper) |
|---|---|---|
| ALFWorld, Qwen 2.5 7B, 134 tasks | 35.8% / 53.0% | 38.1% with projector / 67.9% |
| ALFWorld, Qwen 2.5 14B, 134 tasks | 79.9% / 74.6% | 81.3% / 85.8% |
| PDDL, Qwen 2.5 7B, 60 tasks, 3 seeds, our fixes | 11.9% ± 0.6 | 10.0% ± 2.1 (paper: 16.2% → 21.0%) |

What we found in the logs:

- Retrieved examples were used even when the model itself rated them 2/10 (a cocktail recipe shown for a tyre task).
- Lessons learned in one task family never reached others, but wrong examples did.
- Insights such as "break it down step by step" made the 7B model reply in prose, which the code then read as an invalid action.
- With the 14B model, memory added only 2 tasks over no memory; most of the success came from the model.

Each failure maps to a rule in GuardMind-H: no memory below a confidence threshold, hard filters
by case type and rule version, lessons stored as tested code instead of text, and a confidence
that is checked against outcomes. Details: [`results/`](results) and
[`results/reproduction_notes.md`](results/reproduction_notes.md). Our fixed fork of G-Memory is
linked as a submodule in [`baseline/`](baseline).

## 6. How to run it

The GuardMind-H code uses only the Python standard library. LLM tiers are optional.

```bash
git clone https://github.com/zirakkk/group1-gs-fyp.git
cd group1-gs-fyp
pip install pytest

python -m pytest -q                          # 176 tests, about 15 seconds
python experiments/run_daily.py              # full pipeline, code + memory only, no LLM needed
python experiments/make_dashboard.py         # writes dashboard/index.html (open in a browser)
python experiments/red_team_run.py           # red-team attacks
```

With a local LLM (Ollama) or a cloud model (Groq, key in a local `.env` file as `GROQ_API_KEY`):

```bash
ollama pull qwen2.5:7b                       # see docs/setup.md for the 8k-context copy
python experiments/run_daily.py --small qwen2.5-7b
python experiments/run_pipeline.py --small qwen2.5-7b --large groq:openai/gpt-oss-120b
```

LLM replies are cached, so rerunning an experiment gives the same numbers. Every experiment script
and its result file are listed in [`experiments/README.md`](experiments/README.md). To rebuild the
synthetic data: `python -m guardmind.data.generate_synthetic --out data/synthetic` (seed 2026).

To run the G-Memory baseline, clone with `--recurse-submodules` and follow [`docs/setup.md`](docs/setup.md).

## 7. Repository map

| Folder | What is in it |
|---|---|
| [`guardmind/`](guardmind) | The system: pipeline, rules, escalation, memory, skills, agents |
| [`experiments/`](experiments) | One script per experiment; results in `experiments/results/` |
| [`tests/`](tests) | Unit and integration tests (176) |
| [`data/`](data) | Synthetic datasets and the data format ([`docs/design/data.md`](docs/design/data.md)) |
| [`docs/`](docs) | Design, decision records, results summary, setup |
| [`results/`](results) | G-Memory reproduction results |
| [`baseline/`](baseline) | G-Memory code (our fork, as a submodule) |
| [`CONTRIBUTIONS.md`](CONTRIBUTIONS.md) | Who added what, and why |

## 8. Limits and next steps

- **Synthetic data only.** A data-access request to BHMIS is in progress; no real data has been used.
- **Small scale.** 10 facilities and 162 test cases. A dashboard scale check uses 1,640 random facilities, but accuracy has not been measured at that size.
- **Single-day evidence** caps LLM accuracy near 55%. Next: multi-day evidence.
- **The officer is simulated** by the answer key. Real officers disagree and are slow; this is not modelled yet.
- **Red-team blind spots** (46 of 67 attacks unnoticed) need new detectors.
- **Rule-version filter** showed no effect on data v2, because the rule change there does not change how cases look. A dataset where it does (v3) is planned.

## Credits

G-Memory: Zhang et al., "G-Memory: Tracing Hierarchical Memory for Multi-Agent Systems", NeurIPS
2025. Original code: https://github.com/bingreeky/GMemory. How we work as a team and who did what:
[`CONTRIBUTIONS.md`](CONTRIBUTIONS.md).
