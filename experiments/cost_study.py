"""Cost study (research question 1): how many LLM calls and tokens does each design need?

No real LLM is called: a counting stand-in records every prompt and answers with low confidence
(as the real models did: no LLM answer passed the 0.95 threshold), so the call pattern is the
same as in the real runs. Tokens are estimated as characters / 4.

Designs compared on the same flagger cases (live period):
  one big AI       - every case goes to the large LLM, no memory
  G-Memory-style   - every case goes to the large LLM with 3 past cases as text memory
                     (answer calls only: G-Memory's own memory-update calls would add more)
  ours             - skills and memory first; LLMs only for what is left; officer at the end
"""
import json
import sys
import tempfile
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_daily                                                    # noqa: E402
from guardmind.agents.investigator import Investigator              # noqa: E402
from guardmind.pipeline import daily                                # noqa: E402
from run_pipeline import CALIB, LIVE                                # noqa: E402

LOW = json.dumps({"answer": "no_problem", "confidence": 0.5, "reason": "stand-in"})


def tokens(text: str) -> int:
    return len(text) // 4


def counting_factory(log):
    """Stand-in for make_llm: records (model, prompt) and gives a low-confidence answer."""
    def factory(model):
        def llm(prompt):
            log.append((model, prompt))
            return LOW if not prompt.startswith("You write short alert") else \
                json.dumps({"en": "x", "ur": "y"})          # reporter: refused, template used
        return llm
    return factory


def baselines(cases, calib_cases) -> dict:
    """Prompts the two baseline designs would send for the live cases."""
    inv = Investigator(lambda p: LOW, allowed=daily.INVESTIGATOR_CAUSES, guide=daily.GUIDE)
    examples = [(c["evidence"], c["truth"]) for c in calib_cases if not c["evidence"].get("missing")][-3:]
    out = {}
    for name, ex in (("one big AI", []), ("G-Memory-style", examples)):
        prompts = [inv.build_prompt(c["evidence"], ex) for c in cases if not c["evidence"].get("missing")]
        out[name] = {"calls": len(prompts), "tokens": sum(tokens(p) for p in prompts),
                     "private_sent": sum(c["private"] for c in cases if not c["evidence"].get("missing"))}
    return out


def ours(small="qwen2.5-7b", large="groq:openai/gpt-oss-120b", reporter="groq:openai/gpt-oss-120b") -> dict:
    log = []
    r = run_daily.run(small, large, reporter, llm_factory=counting_factory(log),
                      out_dir=tempfile.mkdtemp())     # fresh folder: no saved replies, every call is counted
    calib = [c for c in r["cases"] if CALIB[0] <= c["date"] <= CALIB[1]]
    n_calib = sum(1 for c in calib if daily.skill_tier(c) is None and not c["private"]
                  and not c["evidence"].get("missing"))
    by_model = defaultdict(lambda: {"calls": 0, "tokens": 0})
    for model, prompt in log:
        kind = "reporter" if prompt.startswith("You write short alert") else model
        by_model[kind]["calls"] += 1
        by_model[kind]["tokens"] += tokens(prompt)
    live_calls = {m: v["calls"] - (n_calib if m in (small, large) else 0) for m, v in by_model.items()}
    auto = [x for x in r["rows"] if x["tier"] != "officer"]
    return {"rows": r["rows"], "auto": auto, "by_model": dict(by_model), "calib_calls_per_model": n_calib,
            "live_calls": live_calls, "live": r["live"], "calib": calib,
            "private_sent": 0}


def main(out="experiments/results/cost_study.txt"):
    o = ours()
    b = baselines(o["live"], o["calib"])
    small, large = "qwen2.5-7b", "groq:openai/gpt-oss-120b"
    tok = {m: v["tokens"] / max(v["calls"], 1) for m, v in o["by_model"].items()}
    live_large = o["live_calls"].get(large, 0)
    live_small = o["live_calls"].get(small, 0)
    lines = [f"live period: {len(o['live'])} flagged cases "
             f"({sum(not c['evidence'].get('missing') for c in o['live'])} have numbers, so a baseline sends them to the LLM)", "",
             f"{'design':<18}{'large-LLM calls':>16}{'large tokens':>14}{'small-LLM calls':>17}{'private sent':>14}"]
    for name, v in b.items():
        lines.append(f"{name:<18}{v['calls']:>16}{v['tokens']:>14}{0:>17}{v['private_sent']:>14}")
    lines.append(f"{'ours':<18}{live_large:>16}{int(live_large * tok.get(large, 0)):>14}{live_small:>17}{0:>14}")
    lines.append(f"{'ours, no LLM tier':<18}{0:>16}{0:>14}{0:>17}{0:>14}")
    lines += ["", f"ours: answered automatically {len(o['auto'])}/{len(o['rows'])} "
              f"(all by skills and memory, {sum(x['answer'] == x['truth'] for x in o['auto'])} correct)",
              "ours, no LLM tier: the same automatic answers, because no LLM answer passed the 0.95 line",
              f"ours: one-off calibration calls per model: {o['calib_calls_per_model']}",
              f"ours: reporter calls (wording saved per cause): {o['by_model'].get('reporter', {}).get('calls', 0)}",
              "", "note: tokens = characters / 4 (estimate); G-Memory's memory-update calls are not counted,",
              "so its real cost is higher than shown."]
    text = "\n".join(lines)
    print(text)
    Path(out).write_text(text + "\n", encoding="utf-8")
    return o, b


if __name__ == "__main__":
    main()
