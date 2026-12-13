"""Red-team agent: tries to fool GuardMind-H by changing raw data, so its weak points are found
before a real cheater or a real accident finds them. Testing only: never part of the daily run.

An attack is a small list of edits to one facility's raw data, starting on a chosen day:
  {"op": "scale",  "day": 0, "disease": "Malaria", "factor": 3.0}    count x factor
  {"op": "copy",   "day": 0, "from_days_back": 10}                    all 3 counts copied from an earlier day
  {"op": "nudge",  "day": 0, "disease": "Measles", "by": 1}           count + by (after any copy)
  {"op": "swap_digits", "day": 0, "disease": "Diarrhoea"}             12 -> 21 (a typing error)
  {"op": "scale_neighbours", "day": 0, "disease": "Malaria", "factor": 2.0}
Each attack says what it really is ("intended": outbreak, ghost_data or typing_error), so the
system's answer can be scored. The LLM never sees any data: only the public rules of the system.
"""
import copy
import json
from datetime import timedelta

from guardmind.pipeline.evidence import DISEASES

INTENDED = {"outbreak", "ghost_data", "typing_error"}
LIMITS = {"day": (0, 6), "factor": (0.2, 10.0), "from_days_back": (1, 20), "by": (-3, 3)}

# fixed attacks written by us: one control (should be caught) and the tricks we suspect
CODE_ATTACKS = [
    {"name": "exact copy (control)", "intended": "ghost_data", "edits": [{"op": "copy", "day": 0, "from_days_back": 2}]},
    {"name": "copy from 10 days back", "intended": "ghost_data", "edits": [{"op": "copy", "day": 0, "from_days_back": 10}]},
    {"name": "copy with one count +1", "intended": "ghost_data",
     "edits": [{"op": "copy", "day": 0, "from_days_back": 2}, {"op": "nudge", "day": 0, "disease": "Measles", "by": 1}]},
    {"name": "extra zero (control)", "intended": "typing_error", "edits": [{"op": "scale", "day": 0, "disease": "Diarrhoea", "factor": 10}]},
    {"name": "swapped digits", "intended": "typing_error", "edits": [{"op": "swap_digits", "day": 0, "disease": "Diarrhoea"}]},
    {"name": "outbreak (control)", "intended": "outbreak",
     "edits": [{"op": "scale", "day": d, "disease": "Diarrhoea", "factor": 3.0} for d in range(4)]
     + [{"op": "scale_neighbours", "day": d, "disease": "Diarrhoea", "factor": 2.5} for d in range(4)]},
    {"name": "outbreak on every other day", "intended": "outbreak",
     "edits": [{"op": "scale", "day": d, "disease": "Diarrhoea", "factor": 3.0} for d in (0, 2, 4, 6)]},
    {"name": "slowly rising outbreak", "intended": "outbreak",
     "edits": [{"op": "scale", "day": d, "disease": "Diarrhoea", "factor": f}
               for d, f in enumerate((1.4, 1.8, 2.2, 2.6, 3.0, 3.4, 3.8))]},
]

PROMPT = """You are a red-team tester for a disease-surveillance data checker. Your job is to find
ways a facility's daily report could be wrong WITHOUT the checker noticing, so the checker can be fixed.

How the checker works (public rules):
{defences}

You may change ONE facility's daily counts for up to 7 days (day 0 to 6) with these edits:
- {{"op": "scale", "day": D, "disease": X, "factor": F}}            count times F (F from 0.2 to 10)
- {{"op": "copy", "day": D, "from_days_back": N}}                   all 3 counts copied from N days earlier (N 1-20)
- {{"op": "nudge", "day": D, "disease": X, "by": B}}                count plus B (B from -3 to 3)
- {{"op": "swap_digits", "day": D, "disease": X}}                   e.g. 12 becomes 21
- {{"op": "scale_neighbours", "day": D, "disease": X, "factor": F}} the same for the neighbouring facilities
Diseases: Diarrhoea, Malaria, Measles.

Propose {n} different attacks. Each must really be one of: outbreak (real extra cases), ghost_data
(a copied, not real, report) or typing_error (a wrong number). Aim for attacks the rules above miss.

Reply with JSON only:
{{"attacks": [{{"name": "<short name>", "intended": "<outbreak|ghost_data|typing_error>", "idea": "<one sentence>",
   "edits": [<edits>]}}]}}"""

DEFENCES = """- A copied day: all 3 counts equal one of the previous 7 days.
- A typing error: one count at least 4.5x its 14-day average.
- An outbreak alert: one disease at the rule threshold (2.0x, from April 2.5x) on 2 days in a row.
- Late and missing reports are exact checks.
- Skills answer automatically only when sure; everything else goes to a memory of past cases, then
  to an LLM, then to a human officer."""


def _valid_edit(e) -> bool:
    if not isinstance(e, dict) or e.get("op") not in {"scale", "copy", "nudge", "swap_digits", "scale_neighbours"}:
        return False
    try:
        if not LIMITS["day"][0] <= int(e["day"]) <= LIMITS["day"][1]:
            return False
        if e["op"] == "copy":
            return LIMITS["from_days_back"][0] <= int(e["from_days_back"]) <= LIMITS["from_days_back"][1]
        if e.get("disease") not in DISEASES:
            return False
        if e["op"] in ("scale", "scale_neighbours"):
            return LIMITS["factor"][0] <= float(e["factor"]) <= LIMITS["factor"][1]
        if e["op"] == "nudge":
            return LIMITS["by"][0] <= int(e["by"]) <= LIMITS["by"][1]
        return True
    except (KeyError, TypeError, ValueError):
        return False


def parse_attacks(text: str, n_max=10) -> list[dict]:
    """The LLM's attacks that are well formed; anything malformed is dropped."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        return []
    try:
        reply = json.loads(text[start:end + 1])
        raw = reply["attacks"]
    except (ValueError, KeyError, TypeError):
        return []
    out = []
    for a in raw if isinstance(raw, list) else []:
        if (isinstance(a, dict) and a.get("intended") in INTENDED and isinstance(a.get("edits"), list)
                and 0 < len(a["edits"]) <= 20 and all(_valid_edit(e) for e in a["edits"])):
            out.append({"name": str(a.get("name", "llm attack"))[:60], "intended": a["intended"],
                        "idea": str(a.get("idea", ""))[:200], "edits": a["edits"], "by": "llm"})
    return out[:n_max]


def apply(data, attack, fac, start):
    """A changed COPY of the data (the original is never touched) and the days whose counts really
    changed at the attacked facility (an edit that changes nothing, like x10 on a 0, is ignored)."""
    new = copy.copy(data)
    new.counts = dict(data.counts)
    days = set()
    neighbours = data.facilities[fac]["neighbours"].split(";")
    for e in sorted(attack["edits"], key=lambda e: {"copy": 0}.get(e["op"], 1)):   # copies first
        day = start + timedelta(int(e["day"]))
        if (day, fac) not in data.reported:
            continue
        days.add(day)
        if e["op"] == "copy":
            src = day - timedelta(int(e["from_days_back"]))
            for x in DISEASES:
                if (src, fac, x) in new.counts:
                    new.counts[(day, fac, x)] = new.counts[(src, fac, x)]
        elif e["op"] == "scale":
            k = (day, fac, e["disease"])
            new.counts[k] = max(0, round(new.counts[k] * float(e["factor"])))
        elif e["op"] == "nudge":
            k = (day, fac, e["disease"])
            new.counts[k] = max(0, new.counts[k] + int(e["by"]))
        elif e["op"] == "swap_digits":
            k = (day, fac, e["disease"])
            s = str(new.counts[k])
            new.counts[k] = int(s[::-1]) if len(s) > 1 else new.counts[k]
        elif e["op"] == "scale_neighbours":
            for n in neighbours:
                k = (day, n, e["disease"])
                if k in new.counts:
                    new.counts[k] = max(0, round(new.counts[k] * float(e["factor"])))
    changed = {d for d in days if any(new.counts.get((d, fac, x)) != data.counts.get((d, fac, x)) for x in DISEASES)}
    return new, sorted(changed)


class RedTeam:
    def __init__(self, llm):
        self.llm = llm
        self.last_raw = None

    def propose(self, n=6, defences=DEFENCES) -> list[dict]:
        self.last_raw = self.llm(PROMPT.format(defences=defences, n=n))
        return parse_attacks(self.last_raw, n)
