"""Reporter agent: writes the alert sentence for the officer, in English and Urdu.

The LLM writes only WORDS. It gets the cause and a list of placeholders such as {facility}
and {count}, never the real numbers, and code fills them in afterwards. So the LLM cannot get
a number wrong or make one up. A reply is refused, and a fixed code template is used instead, if:
  - it is not JSON with "en" and "ur"
  - it contains any digit (English or Urdu digits)
  - it misses a required placeholder, or uses one that does not exist
  - it uses blaming words such as "fraud" (the system says "records need checking")
Private cases never go to the LLM: they always get the template.
"""
import json
import re
from datetime import date, datetime, timedelta

REQUIRED = {
    "outbreak": ["facility", "disease", "count", "avg", "date"],
    "typing_error": ["facility", "disease", "count", "avg", "date"],
    "ghost_data": ["facility", "date", "copied_from"],
    "late_report": ["facility", "date", "days_late"],
    "missing_report": ["facility", "date"],
}
ALL_PLACEHOLDERS = {"facility", "disease", "count", "avg", "ratio", "date", "copied_from", "days_late"}
BANNED_WORDS = ["fraud", "corrupt", "fake", "cheat", "steal", "دھوکہ", "فراڈ", "کرپشن", "جعلی"]
DIGITS = re.compile(r"[0-9\u0660-\u0669\u06F0-\u06F9]")
PLACEHOLDER = re.compile(r"\{(\w+)\}")

TEMPLATES = {
    "outbreak": {
        "en": "{facility} reported {count} {disease} cases on {date}, well above its normal level of {avg}. "
              "Possible outbreak: please check now.",
        "ur": "{facility} میں {date} کو {disease} کے {count} کیس رپورٹ ہوئے، جو معمول ({avg}) سے کافی زیادہ ہیں۔ "
              "ممکنہ وبا: فوری جانچ کریں۔"},
    "typing_error": {
        "en": "{facility}'s report for {date} shows {count} {disease} cases, but the normal level is {avg}. "
              "This may be a typing mistake: please confirm the number.",
        "ur": "{facility} کی {date} کی رپورٹ میں {disease} کے {count} کیس درج ہیں جبکہ معمول {avg} ہے۔ "
              "یہ اندراج کی غلطی ہو سکتی ہے: براہِ کرم تعداد کی تصدیق کریں۔"},
    "ghost_data": {
        "en": "{facility}'s report for {date} is exactly the same as its report for {copied_from}. "
              "The records need checking.",
        "ur": "{facility} کی {date} کی رپورٹ بالکل {copied_from} کی رپورٹ جیسی ہے۔ ریکارڈ کی جانچ ضروری ہے۔"},
    "late_report": {
        "en": "{facility}'s report for {date} arrived {days_late} day(s) late.",
        "ur": "{facility} کی {date} کی رپورٹ {days_late} دن تاخیر سے موصول ہوئی۔"},
    "missing_report": {
        "en": "No report was received from {facility} for {date}.",
        "ur": "{facility} کی {date} کی رپورٹ موصول نہیں ہوئی۔"},
}

PROMPT = """You write short alert messages for district health officers in Balochistan.
Problem found: {cause} ({meaning}).

Write ONE short, polite sentence (two at most) telling the officer what was found and what to do,
in English and in Urdu.
Rules:
- Do NOT write any numbers or dates yourself. Use these placeholders instead, exactly as written:
  {placeholders}
- Every placeholder above must appear in both sentences.
- Never accuse anyone: say the records need checking, never "fraud" or "fake".

Reply with JSON only:
{{"en": "<English sentence>", "ur": "<Urdu sentence>"}}"""

MEANING = {
    "outbreak": "one disease well above normal for days, possible outbreak",
    "typing_error": "one number far above normal at one facility only, possibly mistyped",
    "ghost_data": "a day's report is an exact copy of an earlier day's report",
    "late_report": "the report arrived after its day",
    "missing_report": "no report was received for the day",
}


def values(case: dict, answer: str, facility_name: str | None = None) -> dict:
    """The real values for the placeholders, worked out by code from the case."""
    day, ev = case["date"], case["evidence"]
    out = {"facility": facility_name or case["facility"], "date": day.isoformat()}
    if ev.get("diseases"):
        dis = ev["flagged_disease"]
        if dis not in ev["diseases"]:                                  # "ALL": use the highest ratio
            dis = max(ev["diseases"], key=lambda x: ev["diseases"][x]["ratio"] or 0)
        d = ev["diseases"][dis]
        out.update(disease=dis, count=d["count"], avg=d["avg_14d"], ratio=d["ratio"])
        if ev.get("all_counts_same_as_days_back"):
            out["copied_from"] = (day - timedelta(ev["all_counts_same_as_days_back"])).isoformat()
    if case.get("reported_at"):
        received = datetime.strptime(case["reported_at"], "%Y-%m-%d %H:%M").date()
        out["days_late"] = (received - day).days
    return out


def check_reply(text: str, answer: str) -> dict | None:
    """The LLM's {"en", "ur"} if it follows every rule, else None."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        return None
    try:
        reply = json.loads(text[start:end + 1])
        sentences = {"en": str(reply["en"]).strip(), "ur": str(reply["ur"]).strip()}
    except (ValueError, KeyError, TypeError):
        return None
    for s in sentences.values():
        used = set(PLACEHOLDER.findall(s))
        if (not s or len(s) > 400 or DIGITS.search(s) or not set(REQUIRED[answer]) <= used
                or not used <= ALL_PLACEHOLDERS or any(w in s.lower() for w in BANNED_WORDS)):
            return None
    return sentences


class Reporter:
    def __init__(self, llm=None):
        self.llm = llm                       # llm(prompt) -> text, or None for templates only
        self.last_raw = None                 # kept for the audit log
        self.wording = {}                    # cause -> accepted sentences: one LLM call per cause, ever

    def build_prompt(self, answer: str) -> str:
        names = ", ".join("{" + p + "}" for p in REQUIRED[answer])
        return PROMPT.format(cause=answer, meaning=MEANING[answer], placeholders=names)

    def write(self, case: dict, answer: str, facility_name: str | None = None) -> dict | None:
        """{"en", "ur", "source"} with real values filled in, or None when there is nothing to report."""
        if answer not in REQUIRED:
            return None                                              # no_problem: no alert
        vals = values(case, answer, facility_name)
        if any(p not in vals for p in REQUIRED[answer]):
            return None                                              # case lacks the numbers
        sentences, source = None, "template"
        if self.llm is not None and not case.get("private"):
            if answer not in self.wording:
                try:
                    self.last_raw = self.llm(self.build_prompt(answer))
                    self.wording[answer] = check_reply(self.last_raw, answer)
                except (OSError, RuntimeError):      # model unreachable: use the template this time
                    self.last_raw = None
            sentences = self.wording.get(answer)
            if sentences:
                source = "llm"
        sentences = sentences or TEMPLATES[answer]
        return {"en": sentences["en"].format_map(vals), "ur": sentences["ur"].format_map(vals),
                "source": source}
