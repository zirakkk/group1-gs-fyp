"""Score any list of answers against the answer key (labels.csv).

Input: a CSV with columns date, facility_id, answer (and optionally disease; missing = ALL).
Works for the flagger's output, the pipeline's results, or anything else.

Matching rules:
  - a whole-day problem (disease ALL) matches any answer for that facility and day
  - an outbreak matches any day of its episode, at the main facility or a neighbour listed as raised
  - an answer that matches no planted problem has true cause no_problem

For each problem type:
  caught       = planted problems with at least one answer of that type on them
  missed       = planted problems with none
  false alarms = answers of that type where the true cause is something else
  precision    = right answers of that type / all answers of that type
  recall       = caught / planted
"""
import argparse
import csv
import re
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))    # so "guardmind" can be imported

PROBLEMS = ["outbreak", "typing_error", "ghost_data", "late_report", "missing_report"]
FLAG_TO_ANSWER = {"missing_report": "missing_report", "late_report": "late_report",
                  "copied_day": "ghost_data", "extreme_value": "typing_error", "spike": "outbreak"}


def label_cells(lab) -> set:
    """The (day, facility, disease) cells one label covers."""
    day, fac, dis = date.fromisoformat(lab["date"]), lab["facility_id"], lab["disease"]
    if lab["problem"] != "outbreak":
        return {(day, fac, dis)}
    start, end = (date.fromisoformat(x) for x in re.findall(r"\d{4}-\d{2}-\d{2}", lab["details"])[:2])
    places = [fac] + re.findall(r"(F\d{3}) \(x", lab["details"])
    return {(start + timedelta(k), p, dis) for k in range((end - start).days + 1) for p in places}


def covers(cell, day, fac, dis) -> bool:
    c_day, c_fac, c_dis = cell
    return c_day == day and c_fac == fac and (c_dis == dis or "ALL" in (c_dis, dis))


def score(answers, labels, first=None, last=None) -> dict:
    """answers: dicts with date (date), facility_id, disease, answer. Returns all the numbers."""
    labels = [lab for lab in labels
              if (first is None or lab["date"] >= first.isoformat())
              and (last is None or lab["date"] <= last.isoformat())]
    cells = [(lab, label_cells(lab)) for lab in labels]
    by_place = defaultdict(list)                  # (day, facility) -> labels covering it
    for lab, cs in cells:
        for c in cs:
            by_place[(c[0], c[1])].append((lab, c))

    confusion = defaultdict(Counter)              # true cause -> answer -> count
    caught = set()                                # case_ids caught by an answer of their own type
    for a in answers:
        hits = [lab for lab, c in by_place[(a["date"], a["facility_id"])]
                if covers(c, a["date"], a["facility_id"], a["disease"])]
        same = [lab for lab in hits if lab["problem"] == a["answer"]]
        truth = (same or hits or [{"problem": "no_problem"}])[0]["problem"]
        confusion[truth][a["answer"]] += 1
        caught.update(lab["case_id"] for lab in same)

    rows = {}
    for p in PROBLEMS:
        planted = [lab for lab in labels if lab["problem"] == p]
        got = sum(lab["case_id"] in caught for lab in planted)
        said = sum(confusion[t][p] for t in confusion)
        right = confusion[p][p]
        prec = right / said if said else 0.0
        rec = got / len(planted) if planted else 0.0
        f1 = 2 * prec * rec / (prec + rec) if prec + rec else 0.0
        rows[p] = {"planted": len(planted), "caught": got, "missed": len(planted) - got,
                   "false_alarms": said - right, "precision": prec, "recall": rec, "f1": f1}
    return {"per_problem": rows, "confusion": confusion}


def report(result) -> str:
    lines = [f"{'problem':<15}{'planted':>8}{'caught':>8}{'missed':>8}{'false al.':>10}"
             f"{'precision':>10}{'recall':>8}{'F1':>7}"]
    for p, r in result["per_problem"].items():
        lines.append(f"{p:<15}{r['planted']:>8}{r['caught']:>8}{r['missed']:>8}{r['false_alarms']:>10}"
                     f"{r['precision']:>10.2f}{r['recall']:>8.2f}{r['f1']:>7.2f}")
    conf = result["confusion"]
    answers = sorted({a for row in conf.values() for a in row})
    lines += ["", "confusion (rows = true cause, columns = answer)",
              f"{'':<15}" + "".join(f"{a[:10]:>11}" for a in answers)]
    for t in sorted(conf):
        lines.append(f"{t:<15}" + "".join(f"{conf[t][a]:>11}" for a in answers))
    return "\n".join(lines)


def read_answers(path, auto_only=False) -> list[dict]:
    out = []
    for r in csv.DictReader(open(path, newline="", encoding="utf-8")):
        if auto_only and r.get("tier") == "officer":
            continue
        out.append({"date": date.fromisoformat(r["date"]), "facility_id": r["facility_id"],
                    "disease": r.get("disease") or "ALL", "answer": r["answer"]})
    return out


def flagger_answers(data_dir="data/synthetic") -> list[dict]:
    """The flagger's flags, each read as the problem it most likely points to."""
    from guardmind.pipeline import evidence as ev, flagger
    from guardmind.rules.registry import load_rules
    flags = flagger.run(ev.load(data_dir), load_rules(f"{data_dir}/rules.csv"))
    return [{"date": f["date"], "facility_id": f["facility_id"], "disease": f["disease"],
             "answer": FLAG_TO_ANSWER[f["flag"]]} for f in flags]


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("answers", help="a CSV of answers, or the word 'flagger'")
    ap.add_argument("--labels", default="data/synthetic/labels.csv")
    ap.add_argument("--first", type=date.fromisoformat, help="first day to score (default: all)")
    ap.add_argument("--last", type=date.fromisoformat)
    ap.add_argument("--auto-only", action="store_true", help="skip rows the officer answered")
    args = ap.parse_args()
    answers = flagger_answers() if args.answers == "flagger" else read_answers(args.answers, args.auto_only)
    labels = list(csv.DictReader(open(args.labels, newline="", encoding="utf-8")))
    print(report(score(answers, labels, args.first, args.last)))


if __name__ == "__main__":
    main()
