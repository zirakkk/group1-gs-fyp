"""Try the Reporter agent with a real LLM: one flagged case per problem type.

    python experiments/reporter_run.py --model qwen2.5-7b          (local, Ollama)
    python experiments/reporter_run.py --model groq:openai/gpt-oss-120b
Prints each message and whether the LLM's words were used or the code template.
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from guardmind.agents.llm import groq_llm, ollama_llm         # noqa: E402
from guardmind.agents.reporter import REQUIRED, Reporter      # noqa: E402
from guardmind.pipeline import evidence as ev, flagger        # noqa: E402
from guardmind.rules.registry import load_rules               # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="qwen2.5-7b")
    args = ap.parse_args()
    llm = groq_llm(args.model[5:]) if args.model.startswith("groq:") else ollama_llm(args.model)
    data = ev.load("data/synthetic")
    rules = load_rules("data/synthetic/rules.csv")
    cases = flagger.to_cases(flagger.run(data, rules), data, rules)
    rep, used = Reporter(llm), 0
    for answer in REQUIRED:
        case = next(c for c in cases if c["truth"] == answer and not c["private"])
        out = rep.write(case, answer, data.facilities[case["facility"]]["name"])
        used += out["source"] == "llm"
        print(f"\n[{answer}] case {case['id']}  (source: {out['source']})")
        print("  EN:", out["en"])
        print("  UR:", out["ur"])
        if out["source"] == "template":
            print("  refused LLM reply:", (rep.last_raw or "")[:200])
    print(f"\nLLM wording accepted for {used} of {len(REQUIRED)} problem types")


if __name__ == "__main__":
    main()
