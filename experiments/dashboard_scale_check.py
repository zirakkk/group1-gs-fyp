"""Scale check for the dashboard at the real BHMIS size: 41 districts, 40 facilities each (1,640),
66 primary and 112 secondary diseases, 91 days. The numbers are RANDOM stand-ins in the right shape
(not health data, never shown to users); only the size and speed are being tested.

    python experiments/dashboard_scale_check.py            # writes /tmp/guardmind_scale and prints sizes
    python experiments/dashboard_scale_check.py --browser  # also times the page in Chromium (needs playwright)
"""
import argparse
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import make_dashboard as md   # noqa: E402

N_PRIMARY, N_SECONDARY, N_FAC, N_DAYS = 66, 112, 40, 91


def fake_view(name, diseases, rng):
    facs = [f"{name[:3].upper()}{k:03d}" for k in range(N_FAC)]
    fac_series, series = {}, {}
    for f in facs:
        fac_series[f] = {}
        for x in diseases:
            base = rng.choice((0.2, 0.5, 1, 2, 5, 12))
            c = [None if rng.random() < .05 else max(0, int(rng.gauss(base, base ** .5 + .3))) for _ in range(N_DAYS)]
            fac_series[f][x] = {"c": c, "n": [round(base, 1)] * N_DAYS}
    for x in diseases:
        got = [[(fac_series[f][x]["c"][i], fac_series[f][x]["n"][i]) for f in facs if fac_series[f][x]["c"][i] is not None] for i in range(N_DAYS)]
        series[x] = {"c": [sum(a for a, _ in g) for g in got], "n": [round(sum(b for _, b in g), 1) for g in got], "r": [len(g) for g in got]}
    days = [{"rule": "R2", "limit": 2.5, "emergency": "", "closed": [rng.randint(0, 20), 0, rng.randint(0, 8)], "alerts": [], "urgent": rng.randint(0, 3),
             "expected": [0, 0], "blind": [], "reporting": round(rng.uniform(.75, 1), 3),
             "rising": [[x, round(rng.uniform(2.5, 4), 2)] for x in rng.sample(diseases, rng.randint(0, 3))]} for _ in range(N_DAYS)]
    heat = {f: [rng.choice((1, 1, 1, 1, 1, 1, 1, 1, 2, 0)) for _ in range(N_DAYS)] for f in facs}
    cases = [{"date": md.live_days()[rng.randrange(N_DAYS)].isoformat(), "facility": f, "flag": "spike", "disease": rng.choice(diseases),
              "answer": "no_problem", "by": "officer", "tried": "skill > memory > officer", "verified": True, "truth": "no_problem", "private": False}
             for f in facs for _ in range(15)]
    return {"name": name, "diseases": diseases,
            "facilities": [{"id": f, "name": f"{name} facility {f[-3:]}", "type": "BHU", "level": "primary", "private": False, "alerts": 0,
                            "on_time": heat[f].count(1), "late": heat[f].count(2), "missing": heat[f].count(0)} for f in facs],
            "days": days, "heat": heat, "series": series, "fac_series": fac_series, "events": [], "mix": {"no_problem": [0, len(cases)]},
            "cases": cases, "totals": {"cases": len(cases), "auto": 0, "wrong": 0, "alerts": 0, "blind": 0}}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/guardmind_scale")
    ap.add_argument("--browser", action="store_true")
    args = ap.parse_args()
    rng = random.Random(1)
    registry = {f"P{k:02d}": {"name": f"Primary disease {k:02d}", "level": "primary"} for k in range(1, N_PRIMARY + 1)}
    registry.update({f"S{k:03d}": {"name": f"Secondary disease {k:03d}", "level": "secondary"} for k in range(1, N_SECONDARY + 1)})
    names = [n for dv in md.DIVISIONS.values() for n in dv][:41]
    views = [fake_view(n, list(registry), rng) for n in names]
    out = md.write(md.build(views, [], registry), Path(args.out) / "index.html", split=True)
    files = sorted(out.parent.glob("data/*.json"))
    print(f"districts {len(views)}, facilities {len(views) * N_FAC}, diseases {len(registry)}")
    print(f"index.html {out.stat().st_size // 1024} KB; district files {len(files)}, "
          f"largest {max(f.stat().st_size for f in files) // 1024} KB, all {sum(f.stat().st_size for f in files) // 1024 // 1024} MB")
    if args.browser:
        import subprocess, time
        from playwright.sync_api import sync_playwright
        srv = subprocess.Popen([sys.executable, "-m", "http.server", "8766", "-d", str(out.parent)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        time.sleep(1)
        try:
            with sync_playwright() as p:
                b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1360, "height": 1000}); errs = []
                pg.on("pageerror", lambda e: errs.append(str(e)))
                t = time.time(); pg.goto("http://localhost:8766/index.html"); pg.wait_for_selector("text=Districts needing attention")
                print(f"province page ready in {time.time() - t:.2f} s")
                t = time.time(); pg.click(f"tr[data-pick='{names[5]}']"); pg.wait_for_selector("text=Disease trend")
                print(f"district opened (load {N_FAC} facilities x {len(registry)} diseases) in {time.time() - t:.2f} s")
                t = time.time(); pg.click("#rall"); pg.wait_for_selector(f"text=Show the top 10"); print(f"all {len(registry)} diseases ranked in {time.time() - t:.2f} s")
                pg.click("#disbtn"); pg.fill("#dispick .pq", "secondary disease 07"); n = pg.locator("#dispick .opt").count()
                t = time.time(); pg.keyboard.press("Enter"); pg.wait_for_timeout(50); pg.wait_for_selector("#disbtn")
                print(f"disease search found {n}; chart switched in {time.time() - t:.2f} s")
                t = time.time(); pg.click("nav >> text=Facilities"); pg.wait_for_selector(".heat"); print(f"facility heatmap ({N_FAC} x {N_DAYS}) in {time.time() - t:.2f} s")
                pg.screenshot(path="/tmp/scale_fac.png")
                pg.click("nav >> text=Overview"); pg.wait_for_selector("text=Disease trend"); pg.screenshot(path="/tmp/scale_dist.png", full_page=True)
                print("errors:", errs); b.close()
        finally:
            srv.terminate()


if __name__ == "__main__":
    main()
