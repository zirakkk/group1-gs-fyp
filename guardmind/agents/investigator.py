"""Investigator agent: decides the most likely cause of a flagged case (decision 0002).

- Sees only aggregate numbers (evidence) and up to 3 similar confirmed past cases.
- Must reply in JSON with one answer from a fixed list. Anything else
  (prose, unknown answer, bad confidence) returns None, so the router moves up.
- Refuses private cases: they must never reach an LLM.
- The LLM is a plain function llm(prompt) -> text, so tests use a fake one.
"""
import json

CAUSES = ["outbreak", "typing_error", "ghost_data",
          "late_report", "missing_report", "no_problem"]

PROMPT = """You are the Investigator in a disease surveillance system for Balochistan.
A facility's report was flagged. Decide the most likely cause.

Allowed answers: {allowed}
{guide}
Evidence (numbers only):
{evidence}

Similar confirmed past cases:
{examples}

Reply with JSON only, no other text:
{{"answer": "<one allowed answer>", "confidence": <number from 0 to 1>, "reason": "<one short sentence>"}}"""


def parse_reply(text: str, allowed: list[str]) -> dict | None:
    """Read the model's JSON reply. Returns None if anything is wrong."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        return None
    try:
        reply = json.loads(text[start:end + 1])
        answer = str(reply["answer"]).strip().lower()
        confidence = float(reply["confidence"])
    except (ValueError, KeyError, TypeError):
        return None
    if answer not in allowed or not 0 <= confidence <= 1:
        return None
    return {"answer": answer, "confidence": confidence,
            "reason": str(reply.get("reason", ""))}


class Investigator:
    def __init__(self, llm, allowed=CAUSES, max_examples=3, guide=""):
        self.llm = llm
        self.guide = guide                  # optional: what each cause looks like
        self.allowed = list(allowed)
        self.max_examples = max_examples
        self.last_reply = None              # kept for the audit log

    def build_prompt(self, evidence: dict, examples: list) -> str:
        lines = [f"{i}. evidence {json.dumps(ev)} -> true cause: {cause}"
                 for i, (ev, cause) in enumerate(examples[:self.max_examples], 1)]
        guide = f"\nHow each cause looks:\n{self.guide}\n" if self.guide else ""
        return PROMPT.format(allowed=", ".join(self.allowed), guide=guide,
                             evidence=json.dumps(evidence),
                             examples="\n".join(lines) or "(none)")

    def ask(self, case: dict):
        """Router tier: returns (answer, confidence) or None."""
        if case.get("private"):
            return None                     # never send private data to an LLM
        prompt = self.build_prompt(case["evidence"], case.get("examples", []))
        self.last_reply = parse_reply(self.llm(prompt), self.allowed)
        if self.last_reply is None:
            return None
        return self.last_reply["answer"], self.last_reply["confidence"]
