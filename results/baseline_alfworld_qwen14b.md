# ALFWorld baseline with Qwen 2.5 14B (authors' setup)

## Setup

- Model: Qwen 2.5 14B Instruct through Ollama, context window 8,192 tokens
  (59% GPU / 41% CPU on an RTX 2060 Super 8 GB, 32 GB RAM).
- Code: our G-Memory fork, branch `authors-setup`, commit `1100b37`. It uses
  the authors' prompt template, the 'think:' note in the task description,
  no extra 'think' action, and insights top-k = 5, to match the authors' ALFWorld log.
- Benchmark: ALFWorld 0.3.5, all 134 tasks, max 30 steps per task.
- Commands (no memory, then G-Memory):

      HF_HUB_OFFLINE=1 python tasks/run.py --task alfworld --mas_type autogen --mas_memory empty --reasoning io --max_trials 30 --model qwen2.5-14b
      HF_HUB_OFFLINE=1 python tasks/run.py --task alfworld --mas_type autogen --mas_memory g-memory --reasoning io --max_trials 30 --model qwen2.5-14b --use_projector

## Results

| Setting | Ours | Paper |
|---|---|---|
| No memory | 79.9% (107/134) | 74.63% |
| G-Memory (projector on) | 81.3% (109/134) | 85.82% |
| Gain from memory | +1.5 points (2 tasks) | +11.2 points |

## What this shows

- With the authors' setup and a 14B model, our no-memory result is 5 points
  above the paper, so the setup is reproduced.
- G-Memory is 4.5 points below the paper. Others report lower: 76%, 67% and 72%
  with 14B in GitHub issue #22.
- Memory adds only 2 tasks over no memory, against about 15 in the paper.
  Most of the success comes from the model itself.
- This matches our PDDL finding: retrieval can return weak or unrelated examples
  (one rated 2/10 was still used) and learned insights stay linked to one task
  family. GuardMind-H addresses this with confirmed-only memory, hard filters
  and a minimum-match rule (see docs/design/memory.md).

## Logs

Kept locally in ~/GMemory/.db/qwen2.5-14b/alfworld/autogen/ (not committed: large files).
