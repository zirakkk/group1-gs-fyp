# ALFWorld results

134 test tasks (`eval_out_of_distribution`, the same tasks and order as the authors' 14B log), AutoGen MAS, `--reasoning io`, at most 30 steps per task, `successful_topk 1`, `failed_topk 0`, `insights_topk 5`, `threshold 0`. The metric is success rate: tasks the game reports as won, out of 134. One task is 0.75 points. The brackets give 95% Wilson intervals.

## Main results (authors' ALFWorld prompt)

The prompt matches the authors' ALFWorld log word for word (patch 0007). The first prompts of tasks 0–2 differ from their log only in timestamps.

| Model | No memory | G-Memory | Paper (no memory / G-Memory) |
|---|---|---|---|
| Qwen2.5-7B, 6-bit (`q6_K`) | seed 1: 52.2 [43.8, 60.5]; seed 2: 46.3 [38.0, 54.7]; mean 49.3 | seed 1: 62.7 [54.3, 70.4]; seed 2: 59.0 [50.5, 66.9]; mean 60.8 | 52.99 / 67.91 |
| Qwen2.5-14B, 4-bit (`Q4_K_M`) | 75.4 [67.4, 81.9] | seed 1: 83.6 [76.4, 88.9]; seed 2: 78.4 [70.6, 84.5]; mean 81.0 | 74.63 / 85.82 |

All runs use seed 1 (`PYTHONHASHSEED`) unless marked. The paper's numbers fall inside our intervals in every row. Gain from G-Memory, 7B 2-seed mean: +11.6 (seed 1 +10.5, seed 2 +12.7; paper +14.9). 14B seed 1: +8.2 (paper +11.2).

## 7B prompt chosen on validation

The authors published only a 14B ALFWorld log, so their 7B prompt cannot be checked. We chose the 7B prompt on 42 separate validation tasks (`eval_in_distribution`, 7 per task type, `data/alfworld_val_seen42.json`), never on the test tasks. The decision rule was fixed before the validation runs.

| Validation, 7B 6-bit G-Memory (42 tasks) | Solved |
|---|---|
| Earlier prompt | 20/42 = 47.6% |
| Authors' prompt | 17/42 = 40.5% |

The "earlier prompt" is the released ALFWorld prompt (with `9. think: xxx`) and the PDDL-log headings, i.e. patches 0001–0006 without 0007.

| Test, 7B 6-bit, earlier prompt | No memory | G-Memory | Paper |
|---|---|---|---|
| Qwen2.5-7B | 53.7 [45.3, 62.0] | 73.9 [65.9, 80.6] | 52.99 / 67.91 |

## Supplementary runs

| Run | Result | Note |
|---|---|---|
| 7B 4-bit, authors' prompt, no memory | 41.0 [33.1, 49.5] | 4-bit 7B thinks on about half of its steps under this prompt |
| 7B 4-bit, authors' prompt, G-Memory | 60.4 [52.0, 68.3] | |
| 7B 4-bit, earlier prompt, no memory | 56.7 [48.3, 64.8] | |
| 7B model choice on validation, no memory, authors' prompt | 4-bit 16/42, 6-bit 19/42 | why 7B uses 6-bit |
| 14B G-Memory seed 2, first attempt | 40/48 tasks, stopped | paused for the 7B runs, rerun in full as seed 2 above |

## Setup

- Ollama with flash attention and a q8_0 KV cache, temperature 0 for the agents, 8k context. 0 prompt truncations and 0 out-of-memory events in every run. Every model was 100% on the GPU except 14B (42 of 49 layers).
- 7B 6-bit is `qwen2.5:7b-instruct-q6_K` (sha256 `c5c2505e…`) with qwen2.5:7b's chat template, `data/Modelfile.qwen2.5-7b-q6`.
- No repetition penalty is applied: at temperature 0 the default output equals `repeat_penalty 1.0`.
- The no-memory runs are deterministic. G-Memory's own model calls (insights, task summaries) run at temperature 0.1 with no seed, so G-Memory runs vary between seeds, as the two 14B seeds show.
- Our fixes (patches 0001–0006) apply to both arms, no memory and G-Memory. The re-asks never use an environment step.

## Files

- `logs/*.log.gz`: the full `total_task.log` of every run above. Names: `a7` / `a14` = model, `b` = no memory, `g` = G-Memory, `q6` = 6-bit, `f` = authors' prompt on 4-bit, `e` = earlier prompt on 6-bit, `s1` / `s2` = seed (`a14gf_s2r` is the full seed-2 run), `val_` = validation runs.
- `data/alfworld_val_seen42.json`: the validation task list (patch 0008).
- `../patches/0007`: the authors' ALFWorld prompt. `../patches/0008`: the validation task list.
