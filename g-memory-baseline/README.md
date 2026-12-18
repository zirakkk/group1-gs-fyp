# G-Memory baseline reproduction

A local reproduction of G-Memory (hierarchical multi-agent memory, AutoGen MAS) with Qwen2.5 7B and 14B, served by Ollama on one RTX 2060 (8 GB). The two benchmarks are kept apart:

- [`pddl/`](pddl/): PDDL results (60 tasks, average progress rate), with every run's log.
- [`alfworld/`](alfworld/): ALFWorld results (134 tasks, success rate), with every run's log and the validation task list.

Shared by both:

- `patches/`: our fixes as `git format-patch` files. Apply them to the authors' release as used in `baseline/gmemory` (branch `pddl-authors-prompt`, commit `aa21d34`):

  ```
  cd baseline/gmemory
  git checkout aa21d34
  git am ../../g-memory-baseline/patches/*.patch
  ```

## Headline results

| Benchmark | Model | No memory (ours / paper) | G-Memory (ours / paper) |
|---|---|---|---|
| PDDL | Qwen2.5-14B | 44.1 ± 2.9 / 44.92 | 51.0 ± 3.5 / 55.24 |
| PDDL | Qwen2.5-7B | 14.8 ± 3.3 / 16.17 | 12.8 ± 1.6 / 21.01 |
| ALFWorld | Qwen2.5-14B | 75.4 / 74.63 | 83.6 (seed 2: 78.4) / 85.82 |
| ALFWorld | Qwen2.5-7B (6-bit) | 49.3 (seeds 52.2, 46.3) / 52.99 | 60.8 (seeds 62.7, 59.0) / 67.91 |
| ALFWorld | Qwen2.5-7B (6-bit), prompt chosen on validation | 53.7 / 52.99 | 73.9 / 67.91 |

PDDL: mean ± sd over 3 seeds, average progress rate. ALFWorld: success rate, seed 1 unless marked, authors' ALFWorld prompt unless marked. See [`alfworld/README.md`](alfworld/README.md) for intervals and the validation step.

## Bugs found and fixed (`patches/`, apply on top of `aa21d34`)

1. **Prose instead of actions** (0001). The model sometimes replied with copied observations or planning text, which the env silently mapped to a wrong action. Such replies are now re-asked. An insights note reminds the model to reply with one action only.
2. **Empty-reply loop** (0001). An empty model reply retried forever. Retries are now counted.
3. **Repeat-action loops** (0002). A loop breaker re-asks the solver when it repeats an action the env just rejected.
4. **Only fully solved tasks became examples** (0002). Partly solved tasks (at least 50% progress) are now positive examples too, and insights compare trajectories by progress.
5. **Sparsification did nothing** (0003). `StateChain.pop_state` popped from a copy of the state list, so failed steps were never removed from stored examples. It now pops from the real list. From 0005, only rejected actions are dropped and think steps are kept.
6. **Cross-domain examples** (0003). Retrieval showed, for example, blocksworld examples for gripper tasks. Examples now come from the same domain only (ALFWorld: same task type, 0004).
7. **Context truncation at 14B.** G-Memory prompts reach about 14k tokens at 14B. At num_ctx 8192, Ollama silently cut them and dropped the instructions. 14B G-Memory now runs with 16k context. The 8k run is kept as `pddl/logs/qwen2.5-14b_g14_s1_8k_TRUNCATED.log.gz` and is not counted.
8. **Repeated-thought loops** (0006). The 7B model often repeats the same think step until it runs out of steps. The loop breaker now catches this too.
9. **Wrong prompt for ALFWorld** (0007). An earlier commit had switched the shared prompt template to the headings from the authors' PDDL log for every task. The authors' ALFWorld log uses the released headings, has no `9. think: xxx` command, and puts the think-command note right before the task. ALFWorld now uses exactly that prompt and PDDL keeps its own.
10. **Validation tasks** (0008). `ALFWORLD_TASKS` selects another task list, so settings can be chosen on 42 `eval_in_distribution` tasks and not on the test tasks.
