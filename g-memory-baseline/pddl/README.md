# G-Memory baseline: PDDL results

Local reproduction of G-Memory (hierarchical multi-agent memory) with the AutoGen MAS, on the 60-task PDDL benchmark, with Qwen2.5 7B and 14B served by Ollama on one RTX 2060 (8 GB). The code is the authors' release plus the fixes in `../patches/`; see `../README.md`.

The score is the average goal-progress rate ("ave reward" in the logs, ×100), the metric the paper reports for PDDL. "Solved" counts tasks that reached the full goal.

## Qwen2.5-14B, 3 seeds each

| | barman | blocks | gripper | tyre | **Score** | Solved |
|---|---|---|---|---|---|---|
| Paper, no memory | | | | | **44.92** | |
| Ours, no memory | 0.328 | 0.350 | 0.658 | 0.322 | **44.1 ± 2.9** | 36/180 |
| Paper, G-Memory | | | | | **55.24** | |
| Ours, G-Memory | 0.453 | 0.389 | 0.683 | 0.433 | **51.0 ± 3.5** | 49/180 |

| Seed | No memory | G-Memory | Gain |
|---|---|---|---|
| 1 | 43.3 (11 solved) | 50.1 (15 solved) | +6.8 |
| 2 | 41.6 (11 solved) | 54.9 (19 solved) | +13.3 |
| 3 | 47.4 (14 solved) | 48.0 (15 solved) | +0.6 |

- Our no-memory score matches the paper (44.1 vs 44.92).
- G-Memory beats no memory on every seed: +6.9 points on average and 36% more tasks solved. The paper reports +10.3. Our G-Memory mean is 4.2 points under the paper's; seed 2 matches it.

## Qwen2.5-7B, 3 seeds each, by round of fixes

| Code | No memory | G-Memory |
|---|---|---|
| Paper | 16.17 | 21.01 |
| Released code | 10.8 ± 3.4 | 10.1 ± 2.6 |
| + action-format fixes | 11.9 ± 0.6 | 10.0 ± 2.1 |
| + loop breaker, progress-aware insights | 14.8 ± 3.3 | 11.0 ± 2.0 |
| + sparsification fix, same-domain examples, insights_topk 5 (v4) | 14.8 ± 3.3 | 12.8 ± 1.6 |

v4 per domain (mean of 3 seeds): no memory barman 0.086, blocks 0.172, gripper 0.195, tyre 0.152; G-Memory 0.108, 0.150, 0.127, 0.149. G-Memory solved 8/180 tasks against 5/180 without memory. The authors' own 7B log scores 0.210 and solves 2/60.

At 7B, G-Memory does not beat no memory; at 14B it does. This fits the paper's finding that the gain grows with model size.

## Setup

- AutoGen MAS, `--reasoning io`, 30 steps per task, all 60 tasks.
- Code: the 7B rounds add patches 0001 ("format fixes"), 0002 ("loop breaker") and 0003 ("v4") in turn. All 14B runs use 0001–0003. Patches 0004–0006 came later for ALFWorld. 0005 and 0006 also change PDDL behaviour, but no PDDL run here used them.
- G-Memory settings from the authors' log: successful_topk 1, failed_topk 0, insights_topk 5, threshold 0. No role projector.
- Ollama, Q4_K_M weights, OpenAI-compatible API, temperature 0. Seeds set with `PYTHONHASHSEED` (1, 2, 3).
- 14B runs: 42 of 49 layers on the GPU with num_ctx 8192 (no memory), and 38 layers with num_ctx 16384 (G-Memory). Flash attention and q8_0 KV cache.
- 7B runs: num_ctx 8192, fully on the GPU.
- Runtime on the RTX 2060: about 2.2 h per 14B no-memory run and 4–11 h per 14B G-Memory run.

## Logs

`logs/` holds the gzipped `total_task.log` of every run in the tables:
- `base_*`: released code
- `gmem_*`: released code with G-Memory
- `fix*`: format fixes
- `imp*`: loop breaker and progress-aware insights
- `v4*`: sparsification fix and same-domain examples
- `b14_*` and `g16_*`: 14B, no memory and G-Memory (16k)

For seeds 2 and 3 of v4, the no-memory runs are `impb_s2` and `impb_s3`. The code is identical for no memory, and runs are deterministic.
