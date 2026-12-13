"""Build the GuardMind-H dashboard.

    python experiments/make_dashboard.py                      # one offline file: dashboard/index.html
    python experiments/make_dashboard.py --split              # index.html + one data file per district
    python experiments/make_dashboard.py --reporter groq:openai/gpt-oss-120b

Built to scale to the real BHMIS load: 41 districts, 1,660+ facilities, 66 primary and 112 secondary
diseases. Nothing in the page is written for a fixed number of diseases, districts or facilities:
  - the disease list comes from data/diseases.csv (code, name, level); the real list comes from the
    DHIS2 data elements. A disease in the data but not in the file is still shown.
  - the province view uses small daily summaries per district; a district's detail (facilities,
    disease series, cases, alerts) is loaded only when that district is opened.
  - one file (default) embeds the districts with data, for the offline demo; --split writes one JSON
    file per district, to be served on the office network (e.g. python -m http.server).
Synthetic data only for now: never commit a page or data file built from real data.
"""
import argparse
import csv
import json
import re
import sys
import tempfile
from collections import defaultdict
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import run_daily                                     # noqa: E402
import skill_sharing                                 # noqa: E402
from guardmind.pipeline import emergency, flagger    # noqa: E402
from guardmind.pipeline.evidence import ratio_to_normal   # noqa: E402
from guardmind.rules.registry import rules_for       # noqa: E402
from guardmind.skills import sharing                 # noqa: E402
from run_pipeline import LIVE                        # noqa: E402

TIER = {"skill": "skill", "memory": "memory", "small_llm": "small LLM", "large_llm": "large LLM", "officer": "officer"}
SKILL_NAMES = {"S001-late-report": "Late report", "S002-typing-error": "Typing error", "S003-ghost-data": "Copied report"}
FACILITY_LEVEL = {"BHU": "primary", "RHC": "primary", "DHQ": "secondary", "THQ": "secondary"}
MIN_NORMAL = 1.0          # a disease must normally have at least 1 case a day before its ratio is ranked
MIN_REPORTING = 0.5       # and at least half the district's facilities must have reported that day


def load_registry(path="data/diseases.csv") -> dict:
    """code -> {"name", "level"} from the disease registry (in production: the DHIS2 data elements)."""
    if not Path(path).exists():
        return {}
    return {r["code"]: {"name": r["name"], "level": r["level"]} for r in csv.DictReader(open(path, newline="", encoding="utf-8"))}


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")

DIVISIONS = {
    "Quetta": ["Quetta East", "Quetta West", "Mastung"],
    "Pishin": ["Pishin", "Barshor", "Qilla Abdullah", "Chaman", "Karezat"],
    "Zhob": ["Zhob", "Qilla Saifullah", "Sherani"],
    "Loralai": ["Loralai", "Duki", "Musakhel", "Ziarat"],
    "Koh-e-Suleman": ["Kohlu", "Barkhan", "Upper Dera Bugti"],
    "Sevi": ["Sevi", "South Dera Bugti", "Kachhi", "Harnai", "Lehri"],
    "Naseerabad": ["Naseerabad", "Jaffarabad", "Jhal Magsi", "Sohbatpur", "Usta Muhammad"],
    "Khuzdar": ["Khuzdar", "Kalat", "Surab", "Wadh"],
    "Lasbela": ["Lasbela", "Hub", "Awaran"],
    "Rakhshan": ["Chagai", "Kharan", "Nushki", "Washuk"],
    "Makuran": ["Kech", "Gwadar", "Panjgur", "Tump"],
}
DATA_NOTE = {"Quetta": "Synthetic data for January to June 2026, before Quetta was split into Quetta East and Quetta West.",
             "Pishin": "Synthetic data for January to June 2026.", "Zhob": "Synthetic data (second district, data v3)."}


def live_days():
    out, d = [], LIVE[0]
    while d <= LIVE[1]:
        out.append(d)
        d += timedelta(1)
    return out


def events_for(data, facs):
    """Confirmed problems at these facilities in the live period, for the trend chart."""
    out = []
    lo, hi = LIVE[0].isoformat(), LIVE[1].isoformat()
    for lab in data.labels:
        if lab["facility_id"] not in facs or lab["problem"] not in ("outbreak", "typing_error", "ghost_data"):
            continue
        start = end = lab["date"]
        if lab["problem"] == "outbreak":
            found = re.findall(r"\d{4}-\d{2}-\d{2}", lab["details"])[:2]
            if len(found) == 2:
                start, end = found
        if end < lo or start > hi:
            continue
        out.append({"type": lab["problem"], "fid": lab["facility_id"], "disease": lab["disease"], "start": start, "end": end})
    return out




def district_view(r, district, days):
    """The full detail of one district with data, from one run. Loaded when the district is opened."""
    data, rules, cases = r["data"], r["rules"], {c["id"]: c for c in r["cases"]}
    facs = {f: i for f, i in data.facilities.items() if i["district"] == district}
    diseases = sorted({x for (_, f, x) in data.counts if f in facs})
    rows = [x for x in r["rows"] if x["facility_id"] in facs]
    alerts = [a for a in r["alerts"] if a["facility_id"] in facs]

    fac_series = {}
    for f in facs:
        fac_series[f] = {}
        for x in diseases:
            vals = [ratio_to_normal(data, day, f, x) for day in days]
            fac_series[f][x] = {"c": [v[0] for v in vals], "n": [round(v[1], 1) if v[1] is not None else None for v in vals]}
    series = {}
    for x in diseases:
        c, n, rep = [], [], []
        for i in range(len(days)):
            got = [(fac_series[f][x]["c"][i], fac_series[f][x]["n"][i]) for f in facs if fac_series[f][x]["c"][i] is not None]
            rep.append(len(got))
            c.append(sum(a for a, _ in got) if got else None)
            n.append(round(sum(b or 0 for _, b in got), 1))
        series[x] = {"c": c, "n": n, "r": rep}

    per_day = []
    for i, day in enumerate(days):
        iso = day.isoformat()
        act = rules_for(rules, day, district)
        em = act.emergency
        limit = flagger.spike_threshold(rules, day, district)
        t = emergency.triage(alerts, rules, data.facilities, iso) if em else None
        dr = [x for x in rows if x["date"] == iso]

        def group(a):
            if t and a in t["urgent"]:
                return "urgent"
            if t and any(a in v for v in t["expected"].values()):
                return "expected"
            return "routine"
        day_alerts = [{"facility": data.facilities[a["facility_id"]]["name"], "answer": a["answer"],
                       "by": TIER.get(a["decided_by"], a["decided_by"]), "src": a["message_source"],
                       "en": a["en"], "ur": a["ur"], "group": group(a)} for a in alerts if a["date"] == iso]
        rising = sorted(((x, round(series[x]["c"][i] / series[x]["n"][i], 2)) for x in diseases
                         if series[x]["c"][i] is not None and series[x]["n"][i] >= MIN_NORMAL
                         and series[x]["r"][i] >= MIN_REPORTING * len(facs)
                         and series[x]["c"][i] / series[x]["n"][i] >= limit), key=lambda kv: -kv[1])
        per_day.append({
            "rule": act.base.version, "limit": limit, "emergency": f"{em.version}, {em.emergency_type}" if em else "",
            "closed": [sum(x["tier"] == "skill" for x in dr), sum(x["tier"] in ("memory", "small_llm", "large_llm") for x in dr),
                       sum(x["tier"] == "officer" for x in dr)],
            "alerts": day_alerts,
            "urgent": sum(a["answer"] in ("outbreak", "typing_error", "ghost_data") for a in day_alerts),
            "expected": [sum(x["answer"] == "missing_report" for v in t["expected"].values() for x in v),
                         sum(x["answer"] == "late_report" for v in t["expected"].values() for x in v)] if t else [0, 0],
            "blind": [{"name": s["name"], "days": s["days_without_report"]}
                      for s in emergency.silent_facilities(data, rules, day) if s["facility_id"] in facs] if em else [],
            "reporting": round(sum((day, f) in data.reported for f in facs) / len(facs), 3),
            "rising": [list(kv) for kv in rising],
        })
    heat = {f: [0 if (rep := data.reported.get((day, f))) is None else (2 if rep[:10] != day.isoformat() else 1)
                for day in days] for f in facs}
    mix = defaultdict(lambda: [0, 0])
    for x in rows:
        mix[x["truth"]][0 if x["tier"] != "officer" else 1] += 1
    auto = [x for x in rows if x["tier"] != "officer"]
    return {
        "name": district, "diseases": diseases,
        "facilities": [{"id": f, "name": i["name"], "type": i["type"], "level": FACILITY_LEVEL.get(i["type"], ""),
                        "private": i["private"] == "yes", "alerts": sum(a["facility_id"] == f for a in alerts),
                        "on_time": heat[f].count(1), "late": heat[f].count(2), "missing": heat[f].count(0)} for f, i in facs.items()],
        "days": per_day, "heat": heat, "series": series, "fac_series": fac_series, "events": events_for(data, facs),
        "mix": {k: v for k, v in sorted(mix.items(), key=lambda kv: -sum(kv[1]))},
        "cases": [{"date": x["date"], "facility": data.facilities[x["facility_id"]]["name"], "flag": x["case_id"].split("-")[0],
                   "disease": cases[x["case_id"]]["evidence"]["flagged_disease"], "answer": x["answer"],
                   "by": TIER.get(x["tier"], x["tier"]), "tried": x["tried"].replace(">", " > "),
                   "verified": x.get("verified", True), "truth": x["truth"], "private": x["private"]} for x in rows],
        "totals": {"cases": len(rows), "auto": len(auto), "wrong": sum(x["answer"] != x["truth"] for x in auto),
                   "alerts": len(alerts), "blind": sum(len(d["blind"]) for d in per_day)},
    }


def summary_of(view, division, note) -> dict:
    """The small part of a district that the province view needs: a few numbers per day."""
    return {"name": view["name"], "division": division, "note": note, "facilities": len(view["facilities"]),
            "diseases": len(view["diseases"]), "totals": view["totals"],
            "days": [{"closed": d["closed"], "alerts": len(d["alerts"]), "urgent": d["urgent"], "blind": len(d["blind"]),
                      "rising": d["rising"], "reporting": d["reporting"], "emergency": d["emergency"], "rule": d["rule"]}
                     for d in view["days"]]}


def build(views: list, skills=None, registry=None) -> dict:
    """The manifest (always in the page) and the district views (embedded or written as files)."""
    days = [d.isoformat() for d in live_days()]
    divisions = [{"division": dv, "districts": (["Quetta"] if dv == "Quetta" else []) + names} for dv, names in DIVISIONS.items()]
    div_of = {n: dv["division"] for dv in divisions for n in dv["districts"]}
    registry = dict(registry or {})
    for v in views:
        for x in v["diseases"]:
            registry.setdefault(x, {"name": x, "level": ""})          # in the data but not in the registry
    manifest = {"dates": days, "built": date.today().isoformat(), "divisions": divisions, "skills": skills or [],
                "registry": registry, "districts_total": sum(len(dv["districts"]) for dv in divisions),
                "summaries": {v["name"]: summary_of(v, div_of.get(v["name"], ""), DATA_NOTE.get(v["name"], "")) for v in views},
                "files": {v["name"]: f"data/{slug(v['name'])}.json" for v in views}}
    return {"manifest": manifest, "views": {v["name"]: v for v in views}}


def write(built: dict, out="dashboard/index.html", split=False):
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    page = {"mode": "split" if split else "embedded", "manifest": built["manifest"]}
    if split:
        (out.parent / "data").mkdir(exist_ok=True)
        for name, v in built["views"].items():
            (out.parent / built["manifest"]["files"][name]).write_text(json.dumps(v, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    else:
        page["views"] = built["views"]
    blob = json.dumps(page, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")   # safe inside <script>
    out.write_text(PAGE.replace("__DATA__", blob), encoding="utf-8")
    return out



def skills_table():
    pkg = sharing.package("Quetta+Pishin", skill_sharing.calib_cases(skill_sharing.HOME), f"{skill_sharing.HOME}/labels.csv", None)
    got = sharing.receive(pkg, skill_sharing.calib_cases(skill_sharing.NEW), f"{skill_sharing.NEW}/labels.csv")
    return [{"id": s["skill_id"], "name": SKILL_NAMES.get(s["skill_id"], s["skill_id"]), "home": s["home_test"],
             "zhob": got["local_test"][s["skill_id"]], "rules": s["tested_under_rules"]} for s in pkg["skills"]], got["accepted"]


def zhob_run(reporter="none"):
    """Zhob runs with the skills it accepted after re-testing the package from Quetta and Pishin."""
    _, accepted = skills_table()
    return run_daily.run(reporter_model=reporter, data_dir=skill_sharing.NEW, out_dir=tempfile.mkdtemp(),
                         skill_tier=sharing.skill_tier_with(accepted))

PAGE = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>GuardMind-H</title>
<style>
:root{--ink:#18232f;--ink2:#5d6a79;--ink3:#8b96a3;--line:#e4e8ee;--bg:#f4f6f8;--card:#fff;
--skill:#0f7d5c;--agent:#2563b0;--officer:#c2412d;--amber:#b7791f;--em:#fbe9e5;
--skill-t:#e3f2ec;--agent-t:#e6eef9;--officer-t:#f9e7e3;--amber-t:#fbf0dd;--r:8px}
*{box-sizing:border-box}
html,body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.5 "Segoe UI Variable Text","Segoe UI",system-ui,-apple-system,Roboto,sans-serif;font-variant-numeric:tabular-nums}
button,select,input{font:inherit;color:inherit}
:focus-visible{outline:2px solid var(--agent);outline-offset:2px;border-radius:4px}
.app{display:grid;grid-template-columns:208px 1fr;min-height:100vh}
aside{background:var(--card);border-right:1px solid var(--line);padding:18px 12px;position:sticky;top:0;height:100vh}
.brand{font-weight:700;font-size:17px;padding:0 10px;letter-spacing:-.01em}
.brand small{display:block;font-weight:400;font-size:12px;color:var(--ink2);letter-spacing:0}
nav{margin-top:22px;display:flex;flex-direction:column;gap:2px}
nav button{all:unset;cursor:pointer;padding:8px 10px;border-radius:6px;color:var(--ink2)}
nav button:hover{background:var(--bg);color:var(--ink)}
nav button[aria-current=page]{background:var(--agent-t);color:var(--agent);font-weight:600}
.foot{position:absolute;bottom:16px;left:22px;right:16px;font-size:11.5px;color:var(--ink3);line-height:1.45}
.bar{display:flex;align-items:center;gap:14px;padding:11px 28px;background:var(--card);border-bottom:1px solid var(--line);position:sticky;top:0;z-index:10;flex-wrap:wrap}
.picker{position:relative}
.dsel{display:flex;align-items:center;gap:8px;font-size:12.5px;color:var(--ink2)}
.dsel select{font-size:14px;font-weight:600;color:var(--ink);border:1px solid var(--line);border-radius:8px;padding:6px 10px;background:var(--card);min-width:230px;cursor:pointer}
.dsel small{color:var(--ink3)}
.dl{display:flex;gap:8px;flex-wrap:wrap;align-items:center}
.btn.primary{background:var(--agent);color:#fff;border-color:var(--agent)}.btn.primary:hover{background:#1d4f8f}
.picker>button{all:unset;cursor:pointer;display:flex;align-items:center;gap:10px;border:1px solid var(--line);border-radius:8px;padding:6px 12px;min-width:240px;background:var(--card)}
.picker>button small{color:var(--ink2);font-size:12px}
.picker>button::after{content:"";margin-left:auto;border:5px solid transparent;border-top-color:var(--ink2);transform:translateY(3px)}
.pop{position:absolute;top:calc(100% + 6px);left:0;width:330px;max-height:460px;display:flex;flex-direction:column;background:var(--card);border:1px solid var(--line);border-radius:10px;box-shadow:0 10px 30px rgba(24,35,47,.14);z-index:30}
.pop input{margin:10px;border:1px solid var(--line);border-radius:6px;padding:7px 10px}
.pop .list{overflow:auto;padding:0 6px 8px}
.pop .div{font-size:12px;color:var(--ink3);padding:8px 8px 3px}
.pop .opt{all:unset;display:flex;justify-content:space-between;align-items:center;width:100%;box-sizing:border-box;padding:6px 8px;border-radius:6px;cursor:pointer}
.pop .opt:hover,.pop .opt.act{background:var(--bg)}
.pop .opt .tag{font-size:11px;color:var(--skill);background:var(--skill-t);border-radius:999px;padding:0 8px}
.date{display:inline-flex;align-items:center;gap:4px}
.date button{all:unset;cursor:pointer;width:28px;height:28px;display:grid;place-items:center;border-radius:6px;color:var(--ink2);font-size:18px}
.date button:hover{background:var(--bg)}
.date select{border:1px solid var(--line);border-radius:6px;padding:5px 8px;background:var(--card)}
.spacer{flex:1}
.pill{border-radius:999px;padding:4px 12px;font-size:12.5px;white-space:nowrap;background:var(--bg);color:var(--ink2)}
.pill.em{background:var(--officer);color:#fff;font-weight:600}
main{padding:24px 28px 48px;max-width:1200px}
.view{animation:in .18s ease-out}
@keyframes in{from{opacity:0;transform:translateY(4px)}to{opacity:1;transform:none}}
h1{font-size:24px;line-height:1.2;margin:0;font-weight:650;letter-spacing:-.015em}
.lede{color:var(--ink2);margin:4px 0 20px;max-width:75ch}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin-bottom:16px}
.kpi{background:var(--card);border-radius:var(--r);padding:14px 16px;border:1px solid var(--line)}
.kpi .v{font-size:28px;font-weight:650;line-height:1.15;letter-spacing:-.02em}
.kpi .l{font-size:12.5px;color:var(--ink2)}
.kpi .track{height:4px;background:var(--bg);border-radius:2px;margin-top:9px;overflow:hidden}
.kpi .track i{display:block;height:100%;background:var(--skill)}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:16px 18px;margin-bottom:16px}
.card h2{font-size:15px;margin:0;font-weight:600}
.head2{display:flex;justify-content:space-between;align-items:flex-start;gap:12px;flex-wrap:wrap}
.hint{font-size:12.5px;color:var(--ink2);margin:2px 0 10px;max-width:80ch}
.two{display:grid;grid-template-columns:1fr 1fr;gap:16px}
.legend{display:flex;gap:16px;font-size:12px;color:var(--ink2);flex-wrap:wrap;margin:6px 0 4px;align-items:center}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:6px;vertical-align:-1px}
.legend .ln{width:18px;height:0;border-top:2px solid;border-radius:0;vertical-align:3px}
svg{display:block;width:100%;height:auto;overflow:visible}
svg text{font:11px "Segoe UI",system-ui,sans-serif;fill:var(--ink3)}
.seg{display:inline-flex;background:var(--bg);border-radius:8px;padding:3px}
.seg button{all:unset;cursor:pointer;padding:4px 12px;border-radius:6px;color:var(--ink2);font-size:13px}
.seg button[aria-pressed=true]{background:var(--card);color:var(--ink);font-weight:600;box-shadow:0 1px 2px rgba(24,35,47,.12)}
.ctrls{display:flex;gap:10px;align-items:center;flex-wrap:wrap}
.ctrls select{border:1px solid var(--line);border-radius:6px;padding:4px 8px;background:var(--card);font-size:13px}
.summary{display:flex;gap:26px;flex-wrap:wrap;font-size:13px;color:var(--ink2);margin-top:10px;padding-top:10px;border-top:1px solid var(--line)}
.summary b{color:var(--ink);font-size:15px;margin-right:4px}
.link{all:unset;cursor:pointer;color:var(--agent);font-weight:600}
.link:hover{text-decoration:underline}
#tip{position:fixed;pointer-events:none;background:var(--ink);color:#fff;font-size:12px;padding:7px 10px;border-radius:6px;opacity:0;transition:opacity .12s;z-index:40;max-width:280px;line-height:1.45}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{padding:8px 10px;border-bottom:1px solid var(--line);text-align:left;vertical-align:middle}
th{color:var(--ink2);font-weight:600;font-size:12.5px;background:var(--card);position:sticky;top:0;z-index:1}
td.n,th.n{text-align:right}
tr.click{cursor:pointer}tr.click:hover td{background:#fafbfc}
.minibar{display:inline-block;width:90px;height:6px;background:var(--bg);border-radius:3px;margin-right:8px;vertical-align:middle;overflow:hidden}
.minibar i{display:block;height:100%;background:var(--skill)}
.st{display:inline-block;border-radius:999px;padding:1px 9px;font-size:12px;white-space:nowrap}
.st.skill{background:var(--skill-t);color:var(--skill)}.st.agent{background:var(--agent-t);color:var(--agent)}
.st.officer{background:var(--officer-t);color:var(--officer)}.st.amber{background:var(--amber-t);color:var(--amber)}
.st.plain{background:var(--bg);color:var(--ink2)}
.list li{display:flex;justify-content:space-between;gap:10px;padding:7px 0;border-bottom:1px solid var(--line);font-size:13px}
.list{list-style:none;margin:0;padding:0}.list li:last-child{border-bottom:0}
.alert{padding:10px 0;border-bottom:1px solid var(--line)}
.alert:last-child{border-bottom:0}
.alert .meta{font-size:12px;color:var(--ink2);margin-bottom:2px}
.alert .ur{direction:rtl;text-align:right;font-family:"Urdu Typesetting","Noto Nastaliq Urdu","Jameel Noori Nastaleeq",serif;font-size:19px;line-height:1.9;color:#2b3846}
.alert.urgent{border-left:3px solid var(--officer);padding-left:12px}
.banner{background:var(--em);border-radius:var(--r);padding:11px 16px;margin-bottom:16px;color:#7a2a1c}
.empty{color:var(--ink3);font-size:13px;padding:6px 0}
.nodata{text-align:left;padding:34px 30px}
.nodata h2{font-size:18px;margin-bottom:6px}
.heat{display:grid;grid-template-columns:160px 1fr 200px;align-items:center;gap:0 12px}
.heat .nm{font-size:12.5px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;padding:3px 0}
.heat .stats{font-size:12px;color:var(--ink2);white-space:nowrap}
.cells{display:grid;grid-template-columns:repeat(91,1fr);gap:1px;height:18px}
.cells i{border-radius:1px}
.c1{background:#b9dccb}.c2{background:#efb84a}.c0{background:var(--officer)}
.cells i.now{outline:1.5px solid var(--ink);z-index:1}
.months{display:grid;grid-template-columns:160px 1fr 200px;gap:0 12px;font-size:11.5px;color:var(--ink3);margin-top:4px}
.months div{display:grid;grid-template-columns:30fr 31fr 30fr}
.key{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:14px;padding-top:12px;border-top:1px solid var(--line)}
.key div{display:flex;gap:9px;font-size:12.5px;color:var(--ink2)}
.key b{display:block;color:var(--ink);font-weight:600}
.key i{flex:none;width:14px;height:14px;border-radius:2px;margin-top:2px}
.group{font-size:12px;color:var(--ink2);font-weight:600;margin:14px 0 6px}
.filters{display:flex;gap:12px;align-items:center;margin-bottom:12px;flex-wrap:wrap;font-size:13px}
.filters select,.filters input{border:1px solid var(--line);border-radius:6px;padding:5px 8px;background:var(--card)}
.btn{all:unset;cursor:pointer;border:1px solid var(--line);border-radius:6px;padding:5px 12px;font-size:13px;background:var(--card)}
.btn:hover{background:var(--bg)}
.scroll{max-height:560px;overflow:auto}
@media (max-width:980px){.app{grid-template-columns:1fr}aside{position:static;height:auto;border-right:0;border-bottom:1px solid var(--line)}
 nav{flex-direction:row;flex-wrap:wrap;margin-top:10px}.foot{display:none}.kpis,.two,.key{grid-template-columns:1fr 1fr}
 .heat,.months{grid-template-columns:110px 1fr}.heat .stats,.months>span:last-child{display:none}.picker>button{min-width:0}}
@media (prefers-reduced-motion:reduce){.view{animation:none}#tip{transition:none}}
@media print{aside,.bar,.link,.btn,.ctrls{display:none!important}.app{display:block}main{padding:0}.card{break-inside:avoid;border-color:#ccc}}
.muted{color:var(--ink3)}
.pc{font-size:15px;color:var(--ink2);font-weight:500}
.search{border:1px solid var(--line);border-radius:6px;padding:5px 9px;font-size:13px;min-width:200px}
tr.hot td{background:#fdf3f1}tr.hot:hover td{background:#fbe7e3}
.pop .opt .tag.hot{color:var(--officer);background:var(--officer-t)}
.picker>button.pbtn{min-width:220px;padding:5px 12px}
</style></head><body>
<div class="app">
<aside>
  <div class="brand">GuardMind-H<small>Daily report checking</small></div>
  <nav id="nav">
    <button data-v="overview" aria-current="page">Overview</button>
    <button data-v="report">Daily report</button>
    <button data-v="facilities">Facilities</button>
    <button data-v="cases">Cases</button>
    <button data-v="skills">Skills</button>
  </nav>
  <div class="foot">Synthetic data. The officer's answers are simulated. Private-facility cases never reach an LLM.</div>
</aside>
<div>
  <div class="bar">
    <label class="dsel"><span>District</span><select id="dist"></select><small id="distdiv"></small></label>
    <div class="date"><button id="prev" aria-label="Previous day">&#8249;</button><select id="day" aria-label="Day"></select><button id="next" aria-label="Next day">&#8250;</button></div>
    <div class="spacer"></div>
    <span class="pill" id="rule"></span><span class="pill" id="mode"></span>
  </div>
  <main id="main"></main>
</div>
</div>
<div id="tip" role="tooltip"></div>
<script id="data" type="application/json">__DATA__</script>
<script>
const RAW = JSON.parse(document.getElementById("data").textContent), M = RAW.manifest, N = M.dates.length;
const LOADED = Object.keys(M.summaries), CACHE = {};
const $ = s => document.querySelector(s);
const esc = s => String(s).replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
const nice = s => String(s).replace(/_/g, " ").replace(/^./, c => c.toUpperCase());
const fmt = iso => new Date(iso + "T00:00").toLocaleDateString("en-GB", {day: "numeric", month: "long"});
const pct = (a, b) => b ? Math.round(100 * a / b) : 0;
const COL = {skill: "#0f7d5c", agent: "#2563b0", officer: "#c2412d", amber: "#b7791f", grey: "#c9d1db", line: "#e4e8ee", ink: "#18232f", ink3: "#8b96a3"};
const tagOf = by => by === "skill" ? "skill" : by === "officer" ? "officer" : "agent";
const disName = c => (M.registry[c] || {}).name || c, disLevel = c => (M.registry[c] || {}).level || "";
const PROV = "Balochistan";
const divisionOf = n => (M.divisions.find(d => d.districts.includes(n)) || {}).division || "";
let S = {dist: PROV, day: 0, view: "overview", dis: null, fac: "", shown: 100, fq: "", fsort: "missing", risingAll: false};

// ---------- data: summaries are always here; a district's detail is loaded when it is opened
async function getView(name) {
  if (CACHE[name]) return CACHE[name];
  if (RAW.mode === "embedded") return CACHE[name] = RAW.views[name];
  const r = await fetch(M.files[name]);
  if (!r.ok) throw new Error(`Could not load ${M.files[name]} (${r.status})`);
  return CACHE[name] = await r.json();
}
const sums = () => S.dist === PROV ? LOADED.map(n => M.summaries[n]) : (M.summaries[S.dist] ? [M.summaries[S.dist]] : []);
function dayInfo(i) {
  const ss = sums();
  return {closed: [0, 1, 2].map(k => ss.reduce((a, s) => a + s.days[i].closed[k], 0)),
          emergency: ss.filter(s => s.days[i].emergency).map(s => ({d: s.name, e: s.days[i].emergency})),
          rules: [...new Set(ss.map(s => s.days[i].rule))]};
}
const totals = () => sums().reduce((a, s) => { for (const k in s.totals) a[k] = (a[k] || 0) + s.totals[k]; return a; }, {});

// ---------- tooltip
const tip = $("#tip");
document.addEventListener("mousemove", e => { const t = e.target.closest("[data-tip]");
  if (!t) { tip.style.opacity = 0; return; }
  tip.innerHTML = t.dataset.tip; tip.style.opacity = 1;
  tip.style.left = Math.min(e.clientX + 14, innerWidth - tip.offsetWidth - 8) + "px";
  tip.style.top = Math.min(e.clientY + 14, innerHeight - tip.offsetHeight - 8) + "px"; });

// ---------- searchable picker (used for districts and for diseases)
function picker(anchor, {placeholder, groups, onPick}) {
  closePop();
  anchor.insertAdjacentHTML("beforeend", `<div class="pop" role="dialog"><input class="pq" placeholder="${esc(placeholder)}" autocomplete="off"><div class="list" role="listbox"></div></div>`);
  const pop = anchor.querySelector(".pop"), q = pop.querySelector(".pq"), list = pop.querySelector(".list");
  const draw = () => { const t = q.value.trim().toLowerCase(); let h = "";
    groups.forEach(g => { const items = g.items.filter(it => !t || it.label.toLowerCase().includes(t) || (g.title || "").toLowerCase().includes(t));
      if (!items.length) return; if (g.title) h += `<div class="div">${esc(g.title)}</div>`;
      h += items.slice(0, 300).map(it => `<button class="opt" data-v="${esc(it.value)}"><span>${esc(it.label)}</span>${it.tag ? `<span class="tag ${it.tagClass || ""}">${esc(it.tag)}</span>` : ""}</button>`).join(""); });
    list.innerHTML = h || '<p class="empty" style="padding:8px">Nothing matches that name.</p>';
    const f = list.querySelector(".opt"); if (f) f.classList.add("act"); };
  q.oninput = draw; draw(); q.focus();
  q.onkeydown = e => { const opts = [...list.querySelectorAll(".opt")], i = opts.findIndex(o => o.classList.contains("act"));
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); const j = Math.max(0, Math.min(opts.length - 1, i + (e.key === "ArrowDown" ? 1 : -1)));
      opts.forEach(o => o.classList.remove("act")); if (opts[j]) { opts[j].classList.add("act"); opts[j].scrollIntoView({block: "nearest"}); } }
    if (e.key === "Enter") { e.preventDefault(); if (opts[i]) { closePop(); onPick(opts[i].dataset.v); } }
    if (e.key === "Escape") { e.preventDefault(); closePop(); } };
  list.onclick = e => { const o = e.target.closest(".opt"); if (o) { closePop(); onPick(o.dataset.v); } };
}
function closePop() { document.querySelectorAll(".pop").forEach(p => p.remove()); }
document.addEventListener("click", e => { if (!e.target.closest(".picker")) closePop(); });
$("#dist").innerHTML = `<option value="${PROV}">Balochistan (all districts)</option>` + M.divisions.map(dv =>
  `<optgroup label="${esc(dv.division)} division">${dv.districts.map(n => `<option value="${esc(n)}">${esc(n)}${M.summaries[n] ? "  \u2022 data loaded" : ""}</option>`).join("")}</optgroup>`).join("");
$("#dist").onchange = e => { S.dist = e.target.value; S.fac = ""; S.dis = null; S.shown = 100; render(); };

// ---------- header
$("#day").innerHTML = M.dates.map((d, i) => `<option value="${i}">${fmt(d)}</option>`).join("");
$("#day").onchange = e => { S.day = +e.target.value; render(); };
$("#prev").onclick = () => { S.day = Math.max(0, S.day - 1); render(); };
$("#next").onclick = () => { S.day = Math.min(N - 1, S.day + 1); render(); };
$("#nav").onclick = e => { const b = e.target.closest("button"); if (b) { S.view = b.dataset.v; render(); } };
document.addEventListener("keydown", e => { if (e.target.matches("input,select") || $(".pop")) return;
  if (e.key === "ArrowLeft") $("#prev").click(); if (e.key === "ArrowRight") $("#next").click(); });
function header() {
  $("#dist").value = S.dist;
  $("#distdiv").textContent = S.dist === PROV ? `${LOADED.length} districts with data` : M.summaries[S.dist] ? divisionOf(S.dist) + " division" : divisionOf(S.dist) + " division, no data yet";
  document.querySelectorAll("#nav button").forEach(b => b.dataset.v === S.view ? b.setAttribute("aria-current", "page") : b.removeAttribute("aria-current"));
  $("#day").value = S.day;
  const info = dayInfo(S.day), has = sums().length > 0;
  $("#rule").textContent = has ? "Rules in force: " + info.rules.join(", ") : "No data loaded";
  $("#mode").style.display = has ? "" : "none";
  $("#mode").textContent = info.emergency.length ? "Emergency mode: " + info.emergency.map(x => `${x.d} (${x.e})`).join(", ") : "Normal mode";
  $("#mode").classList.toggle("em", info.emergency.length > 0);
}

// ---------- downloads: every section can be saved
function dl(name, text, type = "text/csv") { const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob(["\ufeff" + text], {type: type + ";charset=utf-8"})); a.download = name; a.click(); }
const csvOf = (cols, rows) => [cols.join(",")].concat(rows.map(r => r.map(v => `"${String(v ?? "").replace(/"/g, '""')}"`).join(","))).join("\n");
const fileTag = () => `${S.dist.replace(/ /g, "_")}_${M.dates[S.day]}`;
function reportDoc(v, i) {
  const d = v.days[i], date = fmt(M.dates[i]), sec = (t, items) => `<h2>${t}</h2>` + (items || "<p>None.</p>");
  const al = a => `<div class="a"><p class="m">${esc(nice(a.answer))}, ${esc(a.facility)}</p><p>${esc(a.en)}</p><p class="ur" dir="rtl" lang="ur">${esc(a.ur)}</p></div>`;
  let body = d.emergency ? `<p class="b">Emergency mode (${esc(d.emergency)}). Late and missing reports are expected: ${d.expected[0]} missing and ${d.expected[1]} late today.</p>`
      + sec("Urgent health alerts", d.alerts.filter(a => a.group === "urgent").map(al).join(""))
      + sec("Blind spots: no report for 2 or more days", d.blind.map(b => `<p>${esc(b.name)}: no report for ${b.days} days. Please phone or visit.</p>`).join(""))
      + sec("Other alerts", d.alerts.filter(a => a.group === "routine").map(al).join(""))
    : sec("Alerts", d.alerts.map(al).join(""));
  return `<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>GuardMind-H daily report, ${esc(v.name)}, ${date}</title><style>
body{font:14px/1.5 "Segoe UI",system-ui,sans-serif;color:#18232f;max-width:760px;margin:32px auto;padding:0 20px}h1{font-size:22px;margin:0}h2{font-size:15px;margin:22px 0 6px}
.s{color:#5d6a79;margin:2px 0 16px}.a{border-bottom:1px solid #e4e8ee;padding:8px 0}.m{font-size:12px;color:#5d6a79;margin:0}.a p{margin:2px 0}
.ur{font-family:"Urdu Typesetting","Noto Nastaliq Urdu",serif;font-size:19px;line-height:1.9;text-align:right}.b{background:#fbe9e5;padding:9px 12px;border-radius:6px}
.f{margin-top:28px;font-size:11.5px;color:#8b96a3}</style></head><body><h1>Daily report: ${esc(v.name)}</h1><p class="s">${esc(divisionOf(v.name))} division, ${date} 2026.
Rules in force: ${d.rule}. ${d.alerts.filter(a => a.group !== "expected").length} health alert(s), ${Math.round(100 * d.reporting)}% of facilities reported.</p>${body}
<p class="f">GuardMind-H. Every number was checked against the raw data before this report was made. Synthetic data.</p></body></html>`;
}
const DL = {
  report: v => dl(`guardmind_report_${fileTag()}.html`, reportDoc(v, S.day), "text/html"),
  reportcsv: v => dl(`guardmind_report_${fileTag()}.csv`, csvOf(["date", "district", "facility", "problem", "group", "decided_by", "english", "urdu"],
    v.days[S.day].alerts.map(a => [M.dates[S.day], v.name, a.facility, a.answer, a.group, a.by, a.en, a.ur]))),
  print: v => { const w = window.open(URL.createObjectURL(new Blob([reportDoc(v, S.day)], {type: "text/html"}))); if (w) w.onload = () => w.print(); },
  diseases: v => dl(`guardmind_diseases_${fileTag()}.csv`, csvOf(["date", "district", "disease", "level", "cases", "normal", "times_normal", "facilities_reported"],
    v.diseases.map(x => { const sr = v.series[x], c = sr.c[S.day], n = sr.n[S.day]; return [M.dates[S.day], v.name, disName(x), disLevel(x), c ?? "", n, c !== null && n >= 1 ? (c / n).toFixed(2) : "", sr.r[S.day]]; }))),
  trend: v => { const sr = S.fac ? v.fac_series[S.fac][S.dis] : v.series[S.dis], who = S.fac ? v.facilities.find(f => f.id === S.fac).name : "all facilities";
    dl(`guardmind_trend_${S.dist.replace(/ /g, "_")}_${S.dis}.csv`, csvOf(["date", "district", "facilities", "disease", "cases", "normal", "alert_line"],
      M.dates.map((d, i) => [d, v.name, who, disName(S.dis), sr.c[i] ?? "", sr.n[i] ?? "", sr.n[i] ? (sr.n[i] * v.days[i].limit).toFixed(1) : ""]))); },
  facilities: v => dl(`guardmind_facility_reporting_${S.dist.replace(/ /g, "_")}.csv`, csvOf(["facility", "date", "report"],
    v.facilities.flatMap(f => v.heat[f.id].map((c, i) => [f.name, M.dates[i], ["missing", "on time", "late"][c]])))),
  attention: () => dl(`guardmind_districts_${M.dates[S.day]}.csv`, csvOf(["date", "district", "division", "mode", "alerts", "urgent_alerts", "diseases_above_alert_line", "blind_spots", "facilities_reporting"],
    sums().map(s => { const d = s.days[S.day]; return [M.dates[S.day], s.name, s.division, d.emergency ? "emergency " + d.emergency : "normal", d.alerts, d.urgent, d.rising.map(([x, r]) => `${disName(x)} ${r}x`).join("; "), d.blind, Math.round(100 * d.reporting) + "%"]; }))),
  provreporting: () => dl(`guardmind_province_reporting.csv`, csvOf(["district", "date", "share_of_facilities_reporting"], sums().flatMap(s => s.days.map((d, i) => [s.name, M.dates[i], d.reporting])))),
};
const dlBtn = (k, label = "Download") => `<button class="btn" data-dl="${k}">${label}</button>`;

// ---------- charts
function bands(x, T, h, test) {
  let s = "", start = null;
  for (let i = 0; i <= N; i++) { const on = i < N && test(i);
    if (on && start === null) start = i;
    if (!on && start !== null) { s += `<rect x="${x(start) - 4}" y="${T}" width="${x(i - 1) - x(start) + 8}" height="${h}" fill="#f6efe1"/>
      <text x="${x(start) - 4}" y="${T - 8}" style="fill:#8a5a12">Emergency, ${fmt(M.dates[start])} to ${fmt(M.dates[i - 1])}</text>`; start = null; } }
  return s;
}
function casesChart() {
  const W = 1000, H = 240, L = 34, B = 24, T = 26, w = W - L - 8, h = H - B - T, bw = w / N, rows = M.dates.map((_, i) => dayInfo(i));
  const max = Math.max(4, ...rows.map(r => r.closed[0] + r.closed[1] + r.closed[2]));
  const x = i => L + w * (i + .5) / N, y = v => T + h - h * v / max;
  let s = bands(x, T, h, i => rows[i].emergency.length > 0);
  for (let v = 0; v <= max; v += Math.ceil(max / 4)) s += `<line x1="${L}" x2="${W - 8}" y1="${y(v)}" y2="${y(v)}" stroke="${COL.line}"/><text x="${L - 8}" y="${y(v) + 4}" text-anchor="end">${v}</text>`;
  rows.forEach((r, i) => { let yy = T + h;
    [[r.closed[0], COL.skill], [r.closed[1], COL.agent], [r.closed[2], COL.officer]].forEach(([v, c]) => { if (!v) return;
      const hh = h * v / max; s += `<rect x="${x(i) - bw * .38}" y="${yy - hh + 1}" width="${bw * .76}" height="${Math.max(1, hh - 1)}" rx="1.5" fill="${c}"/>`; yy -= hh; }); });
  [["April", 0], ["May", 30], ["June", 61]].forEach(([m, i]) => s += `<text x="${x(i)}" y="${H - 6}">${m}</text>`);
  s += `<path d="M${x(S.day) - 5},${T - 3}L${x(S.day) + 5},${T - 3}L${x(S.day)},${T + 4}Z" fill="${COL.ink}"/>`;
  rows.forEach((r, i) => s += `<rect x="${x(i) - bw / 2}" y="${T}" width="${bw}" height="${h}" fill="${i === S.day ? "rgba(24,35,47,.06)" : "transparent"}" data-i="${i}" style="cursor:pointer"
    data-tip="<b>${fmt(M.dates[i])}</b><br>${r.closed[0]} closed by skills<br>${r.closed[1]} by memory or LLM<br>${r.closed[2]} decided by the officer"/>`);
  return `<svg viewBox="0 0 ${W} ${H}" class="pickday" role="img" aria-label="Cases per day and who closed them">${s}</svg>`;
}
function spark(c, n, i, limit) {
  const from = Math.max(0, i - 27), cs = c.slice(from, i + 1), ns = n.slice(from, i + 1), W = 120, H = 26;
  const max = Math.max(1, ...cs.filter(v => v !== null), ...ns.map(v => v * limit));
  const x = j => W * j / Math.max(1, cs.length - 1), y = v => H - 2 - (H - 4) * v / max;
  const line = arr => arr.map((v, j) => v === null ? "" : `${x(j)},${y(v)}`).filter(Boolean).join(" ");
  return `<svg viewBox="0 0 ${W} ${H}" style="width:120px;height:26px" aria-hidden="true"><polyline fill="none" stroke="${COL.officer}" stroke-width="1" stroke-dasharray="3 2" points="${line(ns.map(v => v * limit))}"/>
    <polyline fill="none" stroke="${COL.agent}" stroke-width="1.5" points="${line(cs)}"/></svg>`;
}
function trendSeries(v) {
  const sr = S.fac ? v.fac_series[S.fac][S.dis] : v.series[S.dis];
  const count = sr.c, avg = sr.n.map(x => x || 0), rep = sr.r || sr.c.map(c => c === null ? 0 : 1);
  const limit = v.days.map(d => d.limit), events = v.events.filter(e => (!S.fac || e.fid === S.fac) && e.disease === S.dis);
  return {count, avg, rep, limit, events, nfac: S.fac ? 1 : v.facilities.length};
}
function trendChart(v) {
  const t = trendSeries(v), W = 1000, H = 300, L = 40, B = 26, T = 30, w = W - L - 10, h = H - B - T, idx = d => M.dates.indexOf(d);
  const alert = t.avg.map((a, i) => a * t.limit[i]);
  const max = Math.max(5, ...t.count.filter(c => c !== null), ...alert) * 1.08;
  const x = i => L + w * (i + .5) / N, y = val => T + h - h * val / max;
  let s = bands(x, T, h, i => !!v.days[i].emergency);
  const outb = t.events.filter(e => e.type === "outbreak");
  outb.forEach(e => { const a = Math.max(0, idx(e.start)), b = idx(e.end) < 0 ? N - 1 : idx(e.end);
    s += `<rect x="${x(a) - 4}" y="${T}" width="${x(b) - x(a) + 8}" height="${h}" fill="rgba(194,65,45,.10)" data-tip="<b>Confirmed outbreak</b><br>${fmt(e.start)} to ${fmt(e.end)}"/>`; });
  const step = Math.max(1, Math.ceil(max / 5 / 5) * 5);
  for (let val = 0; val <= max; val += step) s += `<line x1="${L}" x2="${W - 10}" y1="${y(val)}" y2="${y(val)}" stroke="${COL.line}"/><text x="${L - 8}" y="${y(val) + 4}" text-anchor="end">${val}</text>`;
  const path = (arr, col, extra) => { let d = "", pen = false;
    arr.forEach((val, i) => { if (val === null || val === undefined) { pen = false; return; } d += (pen ? "L" : "M") + x(i) + "," + y(val); pen = true; });
    return `<path d="${d}" fill="none" stroke="${col}" ${extra}/>`; };
  s += path(alert, COL.officer, 'stroke-width="1.4" stroke-dasharray="5 4"') + path(t.avg, COL.ink3, 'stroke-width="1.6" stroke-dasharray="2 3"') + path(t.count, COL.agent, 'stroke-width="2"');
  t.count.forEach((c, i) => { if (c !== null && alert[i] > 0 && c > alert[i]) s += `<circle cx="${x(i)}" cy="${y(c)}" r="3.5" fill="${COL.officer}"/>`; });
  t.events.filter(e => e.type === "typing_error").forEach(e => { const i = idx(e.start); if (i < 0 || t.count[i] === null) return; const cx = x(i), cy = y(t.count[i]);
    s += `<path d="M${cx},${cy - 7}L${cx + 6},${cy}L${cx},${cy + 7}L${cx - 6},${cy}Z" fill="${COL.amber}" stroke="#fff" stroke-width="1.5"/>`; });
  [["April", 0], ["May", 30], ["June", 61]].forEach(([m, i]) => s += `<text x="${x(i)}" y="${H - 6}">${m}</text>`);
  s += `<line x1="${x(S.day)}" x2="${x(S.day)}" y1="${T}" y2="${T + h}" stroke="${COL.ink}" stroke-opacity=".3"/>`;
  M.dates.forEach((d, i) => { const ev = t.events.filter(e => idx(e.start) <= i && i <= (idx(e.end) < 0 ? N - 1 : idx(e.end)));
    const c = t.count[i], r = c !== null && t.avg[i] ? (c / t.avg[i]).toFixed(1) : "-";
    s += `<rect x="${x(i) - w / N / 2}" y="${T}" width="${w / N}" height="${h}" fill="transparent" data-i="${i}" style="cursor:pointer"
      data-tip="<b>${fmt(d)}</b><br>${esc(disName(S.dis))}: ${c === null ? "no report" : c + " cases"} (${t.rep[i]} of ${t.nfac} facilities reported)<br>Normal (14-day average): ${t.avg[i].toFixed(1)}<br>${r}x normal; alert line ${t.limit[i]}x${ev.length ? "<br><b>" + [...new Set(ev.map(e => e.type === "outbreak" ? "Confirmed outbreak" : "Typing error"))].join(", ") + "</b>" : ""}"/>`; });
  const real = t.count.filter(c => c !== null), peak = real.length ? Math.max(...real) : 0, peakDay = t.count.indexOf(peak);
  const above = t.count.filter((c, i) => c !== null && alert[i] > 0 && c > alert[i]).length;
  return {svg: `<svg viewBox="0 0 ${W} ${H}" class="pickday" role="img" aria-label="${esc(disName(S.dis))} cases per day against normal and the alert line">${s}</svg>`,
    summary: `<div><b>${real.reduce((a, b) => a + b, 0).toLocaleString()}</b>cases reported</div><div><b>${peak}</b>highest day${peakDay >= 0 ? ", " + fmt(M.dates[peakDay]) : ""}</div>
      <div><b>${above}</b>days above the alert line</div><div><b>${outb.length}</b>confirmed outbreak(s)</div><div><b>${t.events.filter(e => e.type === "typing_error").length}</b>typing error(s)</div>`};
}
function mixChart(mix) {
  const rows = Object.entries(mix).sort((a, b) => (b[1][0] + b[1][1]) - (a[1][0] + a[1][1])), max = Math.max(1, ...rows.map(r => r[1][0] + r[1][1]));
  return `<svg viewBox="0 0 470 ${rows.length * 30 + 4}" role="img" aria-label="Cases by true cause">` + rows.map(([k, [a, o]], i) => {
    const wa = 260 * a / max, wo = 260 * o / max, yy = i * 30;
    return `<text x="120" y="${yy + 17}" text-anchor="end" style="fill:${COL.ink}">${esc(nice(k))}</text>
      ${a ? `<rect x="130" y="${yy + 6}" width="${Math.max(1, wa - 1.5)}" height="16" rx="3" fill="${COL.skill}" data-tip="${esc(nice(k))}: ${a} closed automatically"/>` : ""}
      ${o ? `<rect x="${130 + wa}" y="${yy + 6}" width="${Math.max(1, wo - 1.5)}" height="16" rx="3" fill="${COL.grey}" data-tip="${esc(nice(k))}: ${o} decided by the officer"/>` : ""}
      <text x="${136 + wa + wo}" y="${yy + 18}" style="fill:#5d6a79">${a + o}</text>`; }).join("") + "</svg>";
}
const kpis = t => `<div class="kpis">
  <div class="kpi"><div class="v">${t.cases}</div><div class="l">cases flagged in the live period</div></div>
  <div class="kpi"><div class="v">${t.auto} <span class="pc">${pct(t.auto, t.cases)}%</span></div><div class="l">closed automatically</div><div class="track"><i style="width:${pct(t.auto, t.cases)}%"></i></div></div>
  <div class="kpi"><div class="v" style="color:${t.wrong ? COL.officer : COL.skill}">${t.wrong}</div><div class="l">wrong automatic answers</div></div>
  <div class="kpi"><div class="v">${t.alerts}</div><div class="l">alerts sent, in English and Urdu</div></div></div>`;
const casesCard = () => `<div class="card"><h2>Cases per day, and who closed them</h2><p class="hint">One bar per day. Click a bar to choose that day.</p>
  <div class="legend"><span><i style="background:${COL.skill}"></i>closed by a skill</span><span><i style="background:${COL.agent}"></i>memory or LLM</span><span><i style="background:${COL.officer}"></i>decided by the officer</span><span><i style="background:#f6efe1"></i>declared emergency</span></div>${casesChart()}</div>`;

// ---------- province pages (summaries only, so they stay fast with 41 districts)
function attentionScore(s, i) { const d = s.days[i]; return d.urgent * 3 + d.rising.length * 2 + d.blind * 2 + (1 - d.reporting) * 5; }
function provOverview() {
  const ss = sums(), i = S.day, ranked = [...ss].sort((a, b) => attentionScore(b, i) - attentionScore(a, i));
  const rising = {}; ss.forEach(s => s.days[i].rising.forEach(([dis, r]) => { (rising[dis] = rising[dis] || []).push([s.name, r]); }));
  const risingRows = Object.entries(rising).sort((a, b) => b[1].length - a[1].length || Math.max(...b[1].map(x => x[1])) - Math.max(...a[1].map(x => x[1])));
  return `<h1>Balochistan</h1><p class="lede">${LOADED.length} districts have data loaded (${LOADED.join(", ")}). Every other district appears here as soon as its DHIS2 data is loaded.</p>
  ${kpis(totals())}
  <div class="card"><div class="head2"><div><h2>Districts needing attention, ${fmt(M.dates[i])}</h2><p class="hint">Ranked by urgent health alerts, diseases above their alert line, blind spots and missing reports. Click a district to open it.</p></div>${dlBtn("attention")}</div>
  <table><thead><tr><th>District</th><th>Division</th><th>Today</th><th class="n">Urgent alerts</th><th>Diseases above the alert line</th><th class="n">Blind spots</th><th>Facilities reporting</th></tr></thead><tbody>
  ${ranked.map(s => { const d = s.days[i]; return `<tr class="click" data-pick="${esc(s.name)}"><td><b>${esc(s.name)}</b></td><td>${esc(s.division)}</td>
    <td>${d.emergency ? `<span class="st officer">emergency (${esc(d.emergency)})</span>` : '<span class="st plain">normal</span>'}</td><td class="n">${d.urgent || ""}</td>
    <td>${d.rising.length ? d.rising.slice(0, 3).map(([x, r]) => `${esc(disName(x))} <span class="muted">${r}x</span>`).join(", ") + (d.rising.length > 3 ? ` and ${d.rising.length - 3} more` : "") : '<span class="muted">none</span>'}</td>
    <td class="n">${d.blind || ""}</td><td><span class="minibar"><i style="width:${Math.round(100 * d.reporting)}%;background:${d.reporting < .8 ? COL.officer : COL.skill}"></i></span>${Math.round(100 * d.reporting)}%</td></tr>`; }).join("")}</tbody></table></div>
  <div class="card"><h2>Diseases above their alert line, ${fmt(M.dates[i])}</h2><p class="hint">Across all districts with data. A disease rising in several districts at once needs a provincial response.</p>
  ${risingRows.length ? `<table><thead><tr><th>Disease</th><th>Level</th><th class="n">Districts</th><th>Where</th></tr></thead><tbody>${risingRows.map(([dis, ds]) => `<tr><td><b>${esc(disName(dis))}</b></td><td>${esc(disLevel(dis))}</td><td class="n">${ds.length}</td><td>${ds.map(([n, r]) => `${esc(n)} <span class="muted">${r}x</span>`).join(", ")}</td></tr>`).join("")}</tbody></table>` : '<p class="empty">No disease is above its alert line in any district on this day.</p>'}</div>
  ${casesCard()}`;
}
function provReport() {
  return `<h1>Daily report, ${fmt(M.dates[S.day])}</h1><p class="lede">Balochistan. Open a district to read its alerts in English and Urdu.</p>
  <div class="card"><div class="filters"><span class="spacer"></span>${dlBtn("attention", "Download (CSV)")}</div><table><thead><tr><th>District</th><th>Today</th><th class="n">Alerts</th><th class="n">Urgent</th><th class="n">Blind spots</th><th></th></tr></thead><tbody>
  ${sums().map(s => { const d = s.days[S.day]; return `<tr><td><b>${esc(s.name)}</b></td><td>${d.emergency ? `<span class="st officer">emergency</span>` : '<span class="st plain">normal</span>'}</td>
    <td class="n">${d.alerts}</td><td class="n">${d.urgent}</td><td class="n">${d.blind}</td><td class="n"><button class="link" data-pick="${esc(s.name)}" data-to="report">Open the report</button></td></tr>`; }).join("")}</tbody></table></div>`;
}
function provFacilities() {
  return `<h1>Reporting across the province</h1><p class="lede">Share of each district's facilities that reported, every day. Open a district to see each facility.</p>
  <div class="card"><div class="filters"><span class="spacer"></span>${dlBtn("provreporting", "Download reporting (CSV)")}</div><div class="heat">${sums().map(s => `<div class="nm"><button class="link" data-pick="${esc(s.name)}" data-to="facilities">${esc(s.name)}</button></div>
    <div class="cells">${s.days.map((d, i) => `<i style="background:${d.reporting >= .95 ? "#b9dccb" : d.reporting >= .8 ? "#efb84a" : COL.officer}" class="${i === S.day ? "now" : ""}" data-tip="${esc(s.name)}, ${fmt(M.dates[i])}: ${Math.round(100 * d.reporting)}% of facilities reported"></i>`).join("")}</div>
    <div class="stats">${s.facilities} facilities</div>`).join("")}</div>
  <div class="months"><span></span><div><span>April</span><span>May</span><span>June</span></div><span></span></div>
  <div class="key"><div><i class="c1"></i><span><b>Green</b>95% or more of facilities reported</span></div><div><i class="c2"></i><span><b>Yellow</b>80% to 95% reported</span></div>
  <div><i class="c0"></i><span><b>Red</b>under 80% reported</span></div><div><i style="background:#fff;outline:1.5px solid var(--ink)"></i><span><b>Outlined</b>${fmt(M.dates[S.day])}</span></div></div></div>`;
}
const provCases = () => `<h1>Cases</h1><p class="lede">Choose a district to see its cases.</p><div class="card"><ul class="list">${sums().map(s => `<li><button class="link" data-pick="${esc(s.name)}" data-to="cases">${esc(s.name)}</button><span class="muted">${s.totals.cases} cases</span></li>`).join("")}</ul></div>`;

// ---------- district pages
function noData() {
  return `<div class="card nodata"><h2>${esc(S.dist)}</h2><p class="hint">${esc(divisionOf(S.dist))} division</p><p>No DHIS2 data has been loaded for this district yet.</p>
    <p class="hint">When BHMIS approves data access, this district's daily reports are read from DHIS2 and appear here: cases and who closed them, all reported diseases, facility reporting, the daily report and the skills in use.</p>
    <p>Districts with data now: ${LOADED.map(n => `<button class="link" data-pick="${n}">${n}</button>`).join(", ")}.</p></div>`;
}
function risingTable(v) {
  const i = S.day, lim = v.days[i].limit, q = (S.rq || "").toLowerCase();
  const enough = k => sr => sr.r[k] >= 0.5 * v.facilities.length;
  const rows = v.diseases.map(dis => { const sr = v.series[dis], c = sr.c[i], n = sr.n[i];
    const few = !enough(i)(sr), ratio = c !== null && n >= 1 && !few ? c / n : null;
    const week = sr.c.slice(Math.max(0, i - 6), i + 1).filter((cc, j) => { const k = Math.max(0, i - 6) + j, nn = sr.n[k]; return cc !== null && nn >= 1 && enough(k)(sr) && cc / nn >= v.days[k].limit; }).length;
    return {dis, c, n, ratio, week, few, rep: sr.r[i]}; }).filter(r => (!q || disName(r.dis).toLowerCase().includes(q)) && (!S.lvl || disLevel(r.dis) === S.lvl));
  const levels = [...new Set(v.diseases.map(disLevel))].filter(Boolean);
  rows.sort((a, b) => (b.ratio ?? -1) - (a.ratio ?? -1));
  const shown = S.risingAll ? rows : rows.slice(0, 10);
  return `<div class="card"><div class="head2"><div><h2>Diseases, ranked by how far above normal, ${fmt(M.dates[i])}</h2>
    <p class="hint">${rows.length} of ${v.diseases.length} reported diseases. Red rows are above the alert line (${lim}x normal). A disease is ranked only when at least half the facilities reported (${v.days[i].reporting * 100 | 0}% did today). Click a disease to see its trend.</p></div>
    <div class="ctrls">${dlBtn("diseases")}${levels.length > 1 ? `<div class="seg" id="lvl">${[["", "All"], ...levels.map(l => [l, nice(l)])].map(([k, l]) => `<button aria-pressed="${(S.lvl || "") === k}" data-l="${k}">${l}</button>`).join("")}</div>` : ""}
    <input class="search" id="rq" placeholder="Find a disease" value="${esc(S.rq || "")}"></div></div>
  <div class="${S.risingAll ? "scroll" : ""}" style="${S.risingAll ? "max-height:480px" : ""}"><table><thead><tr><th>Disease</th><th>Level</th><th class="n">Cases today</th><th class="n">Normal</th><th class="n">x normal</th><th class="n">Days above the line, last 7</th><th>Last 4 weeks</th></tr></thead><tbody>
  ${shown.map(r => `<tr class="click ${r.ratio !== null && r.ratio >= lim ? "hot" : ""}" data-dis="${esc(r.dis)}"><td><b>${esc(disName(r.dis))}</b></td><td>${esc(disLevel(r.dis))}</td>
    <td class="n">${r.c ?? "no report"}</td><td class="n">${r.n.toFixed(1)}</td><td class="n">${r.few ? `<span class="muted" title="Only ${r.rep} of ${v.facilities.length} facilities reported">too few reports</span>` : r.ratio === null ? "-" : r.ratio.toFixed(1)}</td><td class="n">${r.week || ""}</td><td>${spark(v.series[r.dis].c, v.series[r.dis].n, i, lim)}</td></tr>`).join("")}</tbody></table></div>
  ${rows.length > 10 ? `<p style="margin:10px 0 0"><button class="link" id="rall">${S.risingAll ? "Show the top 10" : `Show all ${rows.length} diseases`}</button></p>` : ""}</div>`;
}
function distOverview(v) {
  if (!S.dis || !v.diseases.includes(S.dis)) {
    const i = S.day, best = [...v.diseases].sort((a, b) => { const r = x => { const s = v.series[x]; return s.c[i] !== null && s.n[i] >= 1 && s.r[i] >= 0.5 * v.facilities.length ? s.c[i] / s.n[i] : -1; }; return r(b) - r(a); });
    S.dis = best[0];
  }
  const s = M.summaries[v.name], info = dayInfo(S.day), tr = trendChart(v), dn = info.closed.reduce((a, b) => a + b, 0), dayCases = v.cases.filter(c => c.date === M.dates[S.day]);
  return `<h1>${esc(v.name)}</h1><p class="lede">${esc(s.division)} division. ${esc(s.note)} Live period 1 April to 30 June 2026, ${v.facilities.length} facilities, ${v.diseases.length} diseases.</p>
  ${kpis(v.totals)}
  ${todayCard(v)}
  ${risingTable(v)}
  <div class="card"><div class="head2"><div><h2>Disease trend</h2><p class="hint">Daily cases against the normal level. Only facilities that reported that day are counted, so both lines dip when reports are missing.</p></div>
    <div class="ctrls">${dlBtn("trend")}<div class="picker" id="dispick"><button class="pbtn" id="disbtn"><span>${esc(disName(S.dis))}</span><small>${esc(disLevel(S.dis))}</small></button></div>
    <select id="fac" aria-label="Facility"><option value="">All facilities</option>${v.facilities.map(f => `<option value="${f.id}" ${f.id === S.fac ? "selected" : ""}>${esc(f.name)}</option>`).join("")}</select></div></div>
    <div class="legend"><span><i class="ln" style="border-color:${COL.agent}"></i>cases reported</span><span><i class="ln" style="border-color:${COL.ink3};border-top-style:dotted"></i>normal (14-day average)</span>
      <span><i class="ln" style="border-color:${COL.officer};border-top-style:dashed"></i>alert line (${v.days[S.day].limit}x normal)</span><span><i style="background:rgba(194,65,45,.18)"></i>confirmed outbreak</span>
      <span><i style="background:${COL.amber};transform:rotate(45deg) scale(.8)"></i>typing error</span><span><i style="background:${COL.officer};border-radius:50%"></i>above the alert line</span><span><i style="background:#f6efe1"></i>declared emergency</span></div>
    ${tr.svg}<div class="summary">${tr.summary}</div></div>
  ${casesCard()}
  <div class="two"><div class="card"><h2>What the problems were</h2><p class="hint">True cause of every flagged case in the live period.</p>
    <div class="legend"><span><i style="background:${COL.skill}"></i>closed automatically</span><span><i style="background:${COL.grey}"></i>decided by the officer</span></div>${mixChart(v.mix)}</div>
  <div class="card"><div class="head2"><h2>Flagged cases, ${fmt(M.dates[S.day])}</h2><button class="link" data-go="cases">See all cases</button></div>
    <p class="hint">${dn ? `${dn} flagged case(s): ${info.closed[0]} closed by skills, ${info.closed[2]} for the officer.` : "No flagged cases on this day."}</p>
    <ul class="list">${dayCases.map(c => `<li><span>${esc(c.facility)}: ${esc(nice(c.answer))}</span><span class="st ${tagOf(c.by)}">${c.by === "skill" ? "closed by skill" : c.by === "officer" ? "officer decides" : "closed by " + esc(c.by)}</span></li>`).join("")}</ul></div></div>`;
}
function todayCard(v) {
  const d = v.days[S.day], urgent = d.alerts.filter(a => a.group === "urgent"), rest = d.alerts.filter(a => a.group !== "urgent" && a.group !== "expected");
  const listed = urgent.concat(rest), show = listed.slice(0, 4);
  return `<div class="card"><div class="head2"><div><h2>Daily report, ${fmt(M.dates[S.day])}</h2>
    <p class="hint">${listed.length ? `${listed.length} alert(s) for the officer` : "No health alerts"}${d.emergency ? `; emergency mode (${esc(d.emergency)}): ${d.expected[0]} missing and ${d.expected[1]} late reports are expected and counted, not listed` : ""}. ${Math.round(100 * d.reporting)}% of facilities reported.</p></div>
    <div class="dl"><button class="btn primary" data-go="report">Open the full report</button>${dlBtn("report", "Download report")}${dlBtn("reportcsv", "CSV")}${dlBtn("print", "Print")}</div></div>
    ${d.blind.length ? `<div class="alert urgent"><b>Blind spots:</b> ${d.blind.map(b => `${esc(b.name)} (${b.days} days without a report)`).join(", ")}. An outbreak there would not be seen: please phone or visit.</div>` : ""}
    ${show.map(alertHtml).join("")}
    ${listed.length > show.length ? `<p style="margin:8px 0 0"><button class="link" data-go="report">See all ${listed.length} alerts</button></p>` : ""}</div>`;
}
function alertHtml(a) {
  return `<div class="alert ${a.group === "urgent" ? "urgent" : ""}"><div class="meta">${esc(nice(a.answer))}. Decided by ${esc(a.by)}, ${a.src === "llm" ? "LLM wording" : "template wording"}.</div>
    <div>${esc(a.en)}</div><div class="ur" lang="ur">${esc(a.ur)}</div></div>`;
}
function distReport(v) {
  const day = v.days[S.day];
  let h = `<div class="head2"><div><h1>Daily report, ${fmt(M.dates[S.day])}</h1><p class="lede">${esc(v.name)}. What the officer receives today.</p></div><div class="dl">${dlBtn("report", "Download report")}${dlBtn("reportcsv", "CSV")}${dlBtn("print", "Print")}</div></div>`;
  if (day.emergency) {
    const u = day.alerts.filter(a => a.group === "urgent"), o = day.alerts.filter(a => a.group === "routine");
    h += `<div class="banner"><b>Emergency mode in ${esc(v.name)}</b> (${esc(day.emergency)}). Late and missing reports are expected, so they are counted, not listed: ${day.expected[0]} missing and ${day.expected[1]} late today. Health alerts come first.</div>
    <div class="two"><div class="card"><h2>Urgent health alerts</h2>${u.map(alertHtml).join("") || '<p class="empty">None today.</p>'}</div>
    <div class="card"><h2>Blind spots</h2><p class="hint">Facilities with no report for 2 or more days. An outbreak there would not be seen.</p>${day.blind.map(b => `<div class="alert urgent">${esc(b.name)}: no report for ${b.days} days. Please phone or visit.</div>`).join("") || '<p class="empty">None today.</p>'}</div></div>
    ${o.length ? `<div class="card"><h2>Other alerts</h2>${o.map(alertHtml).join("")}</div>` : ""}`;
  } else h += `<div class="card"><h2>${day.alerts.length} alert(s)</h2>${day.alerts.map(alertHtml).join("") || '<p class="empty">No alerts for this district today.</p>'}</div>`;
  return h;
}
function distFacilities(v) {
  const q = S.fq.toLowerCase(), cells = v.facilities.length * N, sum = k => v.facilities.reduce((a, f) => a + f[k], 0);
  const list = v.facilities.filter(f => !q || f.name.toLowerCase().includes(q)).sort((a, b) => S.fsort === "missing" ? b.missing - a.missing || a.name.localeCompare(b.name) : a.name.localeCompare(b.name));
  return `<h1>Facilities</h1><p class="lede">${esc(v.name)}: reporting for every facility on every day. A run of red means a facility has gone silent. Hover a square to see the day.</p>
  <div class="card"><div class="filters"><label>Find <input id="fq" placeholder="facility name" value="${esc(S.fq)}"></label>
    <label>Order <select id="fsort"><option value="missing" ${S.fsort === "missing" ? "selected" : ""}>most missing days first</option><option value="name" ${S.fsort === "name" ? "selected" : ""}>by name</option></select></label>
    <span class="muted">${list.length} of ${v.facilities.length} facilities</span><span class="spacer"></span>${dlBtn("facilities", "Download reporting (CSV)")}</div>
  <div class="heat">${list.map(f => `<div class="nm" title="${esc(f.name)}">${esc(f.name)}${f.private ? ' <span class="st plain">private</span>' : ""}</div>
    <div class="cells">${v.heat[f.id].map((c, i) => `<i class="c${c}${i === S.day ? " now" : ""}" data-tip="${esc(f.name)}, ${fmt(M.dates[i])}: ${["no report", "report on time", "report late"][c]}"></i>`).join("")}</div>
    <div class="stats">${pct(f.on_time, N)}% on time, ${f.missing} missing, ${f.alerts} alerts</div>`).join("")}</div>
  <div class="months"><span></span><div><span>April</span><span>May</span><span>June</span></div><span></span></div>
  <div class="key"><div><i class="c1"></i><span><b>Green: on time</b>The day's report arrived on that day. ${pct(sum("on_time"), cells)}% of facility-days.</span></div>
    <div><i class="c2"></i><span><b>Yellow: late</b>The report arrived on a later day. ${sum("late")} facility-days.</span></div>
    <div><i class="c0"></i><span><b>Red: missing</b>No report was received for that day. ${sum("missing")} facility-days.</span></div>
    <div><i style="background:#fff;outline:1.5px solid var(--ink)"></i><span><b>Outlined: chosen day</b>${fmt(M.dates[S.day])}. Change it with the date at the top.</span></div></div></div>`;
}
function distCases(v) {
  const by = S.cby || "", q = (S.cq || "").toLowerCase();
  const rows = v.cases.filter(c => (!by || c.by === by) && (!q || JSON.stringify(c).toLowerCase().includes(q)));
  return `<h1>Cases</h1><p class="lede">${esc(v.name)}: every flagged case in the live period, who decided it and the path it took through the system.</p>
  <div class="card"><div class="filters"><label>Decided by <select id="cby"><option value="">anyone</option>${[...new Set(v.cases.map(c => c.by))].map(b => `<option ${b === by ? "selected" : ""}>${b}</option>`).join("")}</select></label>
  <label>Search <input id="cq" placeholder="facility, cause or date" value="${esc(S.cq || "")}"></label><span class="muted">${rows.length} of ${v.cases.length} cases</span><span class="spacer"></span><button class="btn" id="csv">Download as CSV</button></div>
  <div class="scroll"><table><thead><tr><th>Date</th><th>Facility</th><th>Flag</th><th>Disease</th><th>Answer</th><th>Decided by</th><th>Path</th><th>Verified</th><th>True cause</th></tr></thead><tbody>
  ${rows.slice(0, S.shown).map(c => `<tr><td>${c.date}</td><td>${esc(c.facility)}${c.private ? " (private)" : ""}</td><td>${esc(nice(c.flag))}</td><td>${esc(disName(c.disease))}</td><td>${esc(nice(c.answer))}</td>
    <td><span class="st ${tagOf(c.by)}">${esc(c.by)}</span></td><td class="muted">${esc(c.tried)}</td><td>${c.verified ? "yes" : "stopped"}</td><td>${esc(nice(c.truth))}</td></tr>`).join("")}</tbody></table></div>
  ${rows.length > S.shown ? `<p style="margin:10px 0 0"><button class="link" id="more">Show ${Math.min(100, rows.length - S.shown)} more</button> <span class="muted">(${S.shown} of ${rows.length} shown)</span></p>` : ""}</div>`;
}
const skills = () => `<h1>Skills</h1><p class="lede">Skills are small, tested checks that close common cases at no model cost. A skill may miss cases, but a single false alarm on the confirmed cases stops it.</p>
  <div class="card"><table><thead><tr><th>Skill</th><th>Tested under</th><th class="n">Quetta and Pishin: caught</th><th class="n">False alarms</th><th class="n">Zhob re-test: caught</th><th class="n">False alarms</th><th>In Zhob</th></tr></thead><tbody>
  ${M.skills.map(s => `<tr><td><b>${esc(s.name)}</b></td><td>${s.rules.join(", ")}</td><td class="n">${s.home.caught} of ${s.home.planted}</td><td class="n">${s.home.false_alarms}</td><td class="n">${s.zhob.caught} of ${s.zhob.planted}</td><td class="n">${s.zhob.false_alarms}</td>
  <td><span class="st ${s.zhob.passed ? "skill" : "amber"}">${s.zhob.passed ? "in use" : "switched off"}</span></td></tr>`).join("")}
  <tr><td><b>Outbreak watch</b></td><td colspan="5" class="muted">Decides one day after the flag. Built, not merged yet.</td><td><span class="st plain">coming</span></td></tr></tbody></table>
  <p class="hint" style="margin-top:12px">A new district receives the skills, not the data, and re-tests each one on its own cases before using it. In Zhob the copied-report skill raised a false alarm, because low counts make chance copies more common, so it is switched off there.</p></div>`;

// ---------- render
const PROV_VIEWS = {overview: provOverview, report: provReport, facilities: provFacilities, cases: provCases, skills};
const DIST_VIEWS = {overview: distOverview, report: distReport, facilities: distFacilities, cases: distCases, skills};
let ticket = 0;
async function render() {
  header(); const my = ++ticket; let html;
  try {
    if (S.dist === PROV) html = PROV_VIEWS[S.view]();
    else if (!M.summaries[S.dist]) html = S.view === "skills" ? skills() : noData();
    else { if (!CACHE[S.dist]) $("#main").innerHTML = `<p class="empty">Loading ${esc(S.dist)}...</p>`;
      const v = await getView(S.dist); if (my !== ticket) return; html = DIST_VIEWS[S.view](v); }
  } catch (err) { html = `<div class="card nodata"><h2>The data for ${esc(S.dist)} could not be loaded</h2><p class="hint">${esc(err.message)}. If you opened the file directly, open the version that has the data inside it, or serve this folder on the network.</p></div>`; }
  $("#main").innerHTML = `<div class="view">${html}</div>`;
  bind();
}
function bind() {
  document.querySelectorAll(".pickday").forEach(g => g.onclick = e => { const t = e.target.closest("[data-i]"); if (t) { S.day = +t.dataset.i; render(); } });
  document.querySelectorAll("[data-go]").forEach(b => b.onclick = () => { S.view = b.dataset.go; render(); });
  document.querySelectorAll("[data-pick]").forEach(r => r.onclick = () => { S.dist = r.dataset.pick; S.dis = null; S.fac = ""; S.shown = 100; if (r.dataset.to) S.view = r.dataset.to; render(); });
  document.querySelectorAll("tr[data-dis]").forEach(r => r.onclick = () => { S.dis = r.dataset.dis; S.fac = ""; render(); setTimeout(() => $("#disbtn") && $("#disbtn").scrollIntoView({block: "center", behavior: "smooth"})); });
  document.querySelectorAll("[data-dl]").forEach(b => b.onclick = async () => { const k = b.dataset.dl; DL[k](S.dist === PROV ? null : await getView(S.dist)); });
  const on = (id, ev, fn) => { const el = $(id); if (el) el[ev] = fn; };
  on("#fac", "onchange", e => { S.fac = e.target.value; render(); });
  on("#rall", "onclick", () => { S.risingAll = !S.risingAll; render(); });
  document.querySelectorAll("#lvl button").forEach(b => b.onclick = () => { S.lvl = b.dataset.l; render(); });
  on("#rq", "oninput", e => { S.rq = e.target.value; const pos = e.target.selectionStart; render().then(() => { const el = $("#rq"); el.focus(); el.setSelectionRange(pos, pos); }); });
  on("#fq", "oninput", e => { S.fq = e.target.value; const pos = e.target.selectionStart; render().then(() => { const el = $("#fq"); el.focus(); el.setSelectionRange(pos, pos); }); });
  on("#fsort", "onchange", e => { S.fsort = e.target.value; render(); });
  on("#cby", "onchange", e => { S.cby = e.target.value; S.shown = 100; render(); });
  on("#cq", "oninput", e => { S.cq = e.target.value; S.shown = 100; const pos = e.target.selectionStart; render().then(() => { const el = $("#cq"); el.focus(); el.setSelectionRange(pos, pos); }); });
  on("#more", "onclick", () => { S.shown += 100; render(); });
  on("#csv", "onclick", async () => { const v = await getView(S.dist), cols = ["date", "facility", "flag", "disease", "answer", "by", "tried", "verified", "truth"];
    const by = S.cby || "", q = (S.cq || "").toLowerCase(), rows = v.cases.filter(c => (!by || c.by === by) && (!q || JSON.stringify(c).toLowerCase().includes(q)));
    const csv = [cols.join(",")].concat(rows.map(r => cols.map(k => `"${String(r[k]).replace(/"/g, '""')}"`).join(","))).join("\n");
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([csv], {type: "text/csv"})); a.download = `guardmind_cases_${S.dist.replace(/ /g, "_")}.csv`; a.click(); });
  on("#disbtn", "onclick", async e => { e.stopPropagation(); if ($("#dispick .pop")) return closePop(); const v = await getView(S.dist), i = S.day;
    const ratio = x => { const s = v.series[x]; return s.c[i] !== null && s.n[i] >= 1 && s.r[i] >= 0.5 * v.facilities.length ? s.c[i] / s.n[i] : null; };
    const levels = [...new Set(v.diseases.map(disLevel))];
    picker($("#dispick"), {placeholder: `Search ${v.diseases.length} diseases`, onPick: x => { S.dis = x; render(); },
      groups: levels.map(l => ({title: l ? nice(l) + " level" : "Other", items: v.diseases.filter(x => disLevel(x) === l).sort((a, b) => disName(a).localeCompare(disName(b)))
        .map(x => { const r = ratio(x); return {value: x, label: disName(x), tag: r === null ? "" : r.toFixed(1) + "x", tagClass: r !== null && r >= v.days[i].limit ? "hot" : ""}; })}))}); });
}
const start = M.summaries.Pishin ? M.summaries.Pishin.days.map((d, i) => [d.blind, i]).sort((a, b) => b[0] - a[0])[0][1] : 0;
S.day = start; render();
</script></body></html>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--reporter", default="none", help="model for alert wording (none = templates)")
    ap.add_argument("--out", default="dashboard/index.html")
    ap.add_argument("--split", action="store_true", help="one data file per district, for serving on a network")
    args = ap.parse_args()
    r_home = run_daily.run(reporter_model=args.reporter)
    r_zhob = zhob_run(args.reporter)
    days = live_days()
    views = [district_view(r_home, "Quetta", days), district_view(r_home, "Pishin", days), district_view(r_zhob, "Zhob", days)]
    skills, _ = skills_table()
    out = write(build(views, skills, load_registry()), args.out, args.split)
    size = sum(p.stat().st_size for p in [out, *out.parent.glob("data/*.json")] if args.split or p == out) // 1024
    print(f"dashboard written to {out} ({size} KB{', with one data file per district' if args.split else ''}): open it in a browser")


if __name__ == "__main__":
    main()
