# experiments

One script per experiment. Each writes its result file to `experiments/results/`.
Run every command from the repository root. Scripts that need no LLM run in seconds;
LLM replies are cached in `experiments/results/llm_cache/`, so reruns give the same numbers.

| Script | Question it answers | LLM needed? | Result file(s) |
|---|---|---|---|
| `evaluate.py` | Scores any list of answers against the answer key | No | `flagger_eval.txt` |
| `investigator_live.py` | Can a 7B model tell the cause of a flagged case from numbers alone? (data v1) | Yes (Ollama) | `investigator_live.md`, `investigator_live_*.csv` |
| `investigator_memory.py` | Does memory help the LLM? Evidence vs guide vs memory vs nearest case (data v2) | Yes (Ollama) | `investigator_v2.md`, `v2_*.csv` |
| `memory_ablation.py` | Our filtered memory vs G-Memory-style memory, no LLM | No | `memory_ablation.md`, `memory_ablation_*.csv` |
| `run_pipeline.py` | The full escalation ladder with calibration, at several thresholds | Optional | `pipeline.md`, `pipeline_*.txt/csv` |
| `run_daily.py` | End to end: raw data, flagger, pipeline, verifier, reporter, daily reports | Optional | `run_daily.txt`, `daily_alerts.csv`, `daily_report_example.md` |
| `cost_study.py` | How many LLM calls and tokens each design needs | No (counting stand-in) | `cost_study.txt` |
| `skill_writer_run.py` | Can an LLM propose a skill rule that passes the tests? | Yes | `skill_writer_qwen7b.txt` |
| `skill_sharing.py` | Do skills travel to a new district (Zhob) if re-tested first? | No | `skill_sharing.txt`, `skill_package_quetta_pishin.json` |
| `emergency_compare.py` | How much does emergency mode cut what an officer must read during a flood? | No | `emergency_compare.txt` |
| `red_team_run.py` | Which attacks fool the system or go unnoticed? | Optional (`--llm` for LLM-made attacks) | `red_team.txt`, `red_team_gpt-oss-120b.txt`, `red_team_attacks_*.json` |
| `reporter_run.py` | Can the Reporter write safe English and Urdu alerts? | Yes | `reporter_qwen7b.txt`, `reporter_gptoss120b.txt` |
| `make_dashboard.py` | Builds the offline dashboard (`dashboard/index.html`) | Optional | (not committed) |
| `dashboard_scale_check.py` | Does the dashboard stay fast at real BHMIS size (1,640 facilities)? | No | prints sizes |

Model names: a plain name such as `qwen2.5-7b` is a local Ollama model; `groq:<model>` (for example
`groq:openai/gpt-oss-120b`) uses the Groq cloud API with `GROQ_API_KEY` from a local `.env` file.

A summary of all findings is in [`docs/results.md`](../docs/results.md).
