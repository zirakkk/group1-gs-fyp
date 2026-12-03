"""Synthetic data v2 generator for GuardMind-H (DHIS2-style daily counts).

Everything here is invented: facility names, normal levels and error rates
are assumptions, not real BHMIS figures. Same seed gives the same files.

Changes from v1:
- No planted problem in the first 14 days (warm-up for the 14-day average).
- 30 cases of each problem type in the normal period, including hard cases.
- Planted problems inside the E1 flood (Pishin, 1-15 June), not only late/missing.
- Ghost copies are labelled with how likely the match is by chance.
- Days that only look like a problem (chance copies, natural spikes) are
  labelled no_problem, so false alarms can be counted fairly.
- facilities.csv has a `private` column (private data never goes to an LLM).

Run:  python -m guardmind.data.generate_synthetic --out data/synthetic
"""
import argparse
import csv
import math
import random
from datetime import date, timedelta
from pathlib import Path

SEED = 2026
START, END = date(2026, 1, 1), date(2026, 6, 30)
WARMUP_END = date(2026, 1, 15)            # nothing planted before this day
FLOOD_START, FLOOD_END, FLOOD_AREA = date(2026, 6, 1), date(2026, 6, 15), "Pishin"
DISEASES = ["Diarrhoea", "Malaria", "Measles"]
FRIDAY_FACTOR = 0.6

# facility_id, name, district, type, neighbours, private
FACILITIES = [
    ("F001", "Quetta RHC A", "Quetta", "RHC", "F002;F003;F004", "no"),
    ("F002", "Quetta BHU A", "Quetta", "BHU", "F001;F003;F005", "no"),
    ("F003", "Quetta BHU B", "Quetta", "BHU", "F001;F002;F006", "no"),
    ("F004", "Quetta RHC B", "Quetta", "RHC", "F001;F005;F006", "no"),
    ("F005", "Quetta BHU C", "Quetta", "BHU", "F002;F004;F006", "yes"),
    ("F006", "Quetta BHU D", "Quetta", "BHU", "F003;F004;F005", "no"),
    ("F007", "Pishin RHC A", "Pishin", "RHC", "F008;F009;F010", "no"),
    ("F008", "Pishin BHU A", "Pishin", "BHU", "F007;F009", "no"),
    ("F009", "Pishin BHU B", "Pishin", "BHU", "F007;F008;F010", "no"),
    ("F010", "Pishin BHU C", "Pishin", "BHU", "F007;F009", "no"),
]
# normal daily level per disease (Diarrhoea, Malaria, Measles), same as v1
LEVELS = {
    "F001": (20, 6, 3.5), "F002": (6, 3, 3), "F003": (10, 3, 2), "F004": (15, 7, 3),
    "F005": (9.5, 4.5, 2.5), "F006": (6.5, 2.5, 2.5), "F007": (19, 7, 3),
    "F008": (10, 2, 2), "F009": (9, 3, 2), "F010": (9, 3, 1.5),
}
# planted cases in the normal period (outside the flood)
N_NORMAL = {"outbreak": 30, "typing_error": 30, "ghost_data": 30,
            "late_report": 30, "missing_report": 30}
N_HARD = {"outbreak": 4, "typing_error": 5, "ghost_data": 5}
N_FLOOD = {"outbreak": 1, "typing_error": 2, "ghost_data": 2}
FLOOD_MISSING, FLOOD_LATE = 0.35, 0.35    # share of other Pishin flood days
QUIET_DAYS = 14                           # no other spike of the same disease this close at a facility

DAYS = [START + timedelta(i) for i in range((END - START).days + 1)]
FAC = {f[0]: f for f in FACILITIES}
NEIGHBOURS = {f[0]: f[4].split(";") for f in FACILITIES}
DISTRICT = {f[0]: f[2] for f in FACILITIES}


def poisson(rng, lam):
    """Poisson random number (Knuth's method; fine for small lam)."""
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def level(fac, disease, day):
    lam = LEVELS[fac][DISEASES.index(disease)]
    return lam * (FRIDAY_FACTOR if day.weekday() == 4 else 1.0)


def pmf(k, lam):
    return math.exp(-lam) * lam ** k / math.factorial(k)


def in_flood(day, fac):
    return FLOOD_START <= day <= FLOOD_END and DISTRICT[fac] == FLOOD_AREA


class Generator:
    def __init__(self, seed=SEED):
        self.rng = random.Random(seed)
        self.counts = {}            # (day, fac, disease) -> count
        self.reported = {}          # (day, fac) -> "YYYY-MM-DD HH:MM", absent = missing
        self.busy = {}              # (day, fac) -> what was planted there
        self.spikes = {(f, x): [] for f in FAC for x in DISEASES}   # planted spike days
        self.labels = []
        self.planted = set()       # (day, fac, disease) changed by an outbreak or typing error

    # ---------- base data ----------
    def base(self):
        for d in DAYS:
            for f in FAC:
                for x in DISEASES:
                    self.counts[(d, f, x)] = poisson(self.rng, level(f, x, d))
                self.reported[(d, f)] = self.time_on(d, 13, 17)

    def time_on(self, d, h1, h2):
        return f"{d.isoformat()} {self.rng.randint(h1, h2):02d}:{self.rng.randint(0, 59):02d}"

    # ---------- helpers ----------
    def free(self, d, f, flood):
        """Can a new problem go on this facility-day?"""
        return (WARMUP_END <= d <= END and (d, f) not in self.busy
                and (d, f) in self.reported and in_flood(d, f) == flood)

    def quiet(self, f, x, first, last):
        """No other planted spike of disease x at facility f within QUIET_DAYS (keeps the 14-day average clean)."""
        return all(s < first - timedelta(QUIET_DAYS) or s > last + timedelta(QUIET_DAYS)
                   for s in self.spikes[(f, x)])

    def pick_day(self, lo=WARMUP_END, hi=END):
        return lo + timedelta(self.rng.randint(0, (hi - lo).days))

    def label(self, d, f, disease, problem, details, difficulty="normal"):
        self.labels.append({"date": d.isoformat(), "facility_id": f, "disease": disease,
                            "problem": problem, "details": details, "difficulty": difficulty})

    def tries(self, place, *args, n=20000):
        for _ in range(n):
            if place(*args):
                return
        raise RuntimeError(f"could not place {place.__name__}{args}")

    # ---------- planted problems ----------
    def outbreak(self, flood, mult=3.0, n_nb=None, lo=WARMUP_END, hi=END, note="", hard=False):
        f = self.rng.choice(sorted(FAC))
        x = self.rng.choice(DISEASES)
        start = self.pick_day(lo, hi)
        length = self.rng.randint(3, 5)
        days = [start + timedelta(i) for i in range(length)]
        nbs = self.rng.sample(NEIGHBOURS[f], n_nb or self.rng.randint(1, 2))
        group = [f] + nbs
        if not all(self.free(d, g, flood) for d in days for g in group):
            return False
        if not all(self.quiet(g, x, days[0], days[-1]) for g in group):
            return False
        nb_mult = {g: round(self.rng.uniform(1.8, 2.4), 1) for g in nbs}
        for d in days:
            for g in group:
                m = mult if g == f else nb_mult[g]
                self.counts[(d, g, x)] = poisson(self.rng, level(g, x, d) * m)
                self.busy[(d, g)] = "outbreak"
                self.planted.add((d, g, x))
        for g in group:
            self.spikes[(g, x)].extend(days)
        raised = ", ".join(f"{g} (x{nb_mult[g]})" for g in nbs)
        self.label(start, f, x, "outbreak",
                   f"{note}{x} x{mult} of normal for {length} days ({days[0]} to {days[-1]}); "
                   f"also raised at {raised} on the same days",
                   "hard" if hard else "normal")
        return True

    def typing_error(self, flood, hard=False):
        f, x, d = self.rng.choice(sorted(FAC)), self.rng.choice(DISEASES), self.pick_day()
        if not self.free(d, f, flood) or not self.quiet(f, x, d, d):
            return False
        true = self.counts[(d, f, x)]
        if hard:                              # swapped digits, e.g. 13 -> 31
            s = str(true)
            if len(s) != 2 or s[1] <= s[0]:
                return False
            recorded, how = int(s[::-1]), "digits swapped"
        else:                                 # an extra zero
            if true < 3:
                return False
            recorded, how = true * 10, "x10, extra zero"
        self.counts[(d, f, x)] = recorded
        self.busy[(d, f)] = "typing_error"
        self.planted.add((d, f, x))
        self.spikes[(f, x)].append(d)
        self.label(d, f, x, "typing_error", f"true count {true}, recorded {recorded} ({how})",
                   "hard" if hard else "normal")
        return True

    def chance_of_match(self, f, src, target):
        """How likely it is that `target` matches `src` by pure chance."""
        return math.prod(pmf(self.counts[(src, f, x)], level(f, x, target)) for x in DISEASES)

    def ghost(self, flood, hard=False):
        f, d = self.rng.choice(sorted(FAC)), self.pick_day()
        src = d - timedelta(self.rng.randint(1, 7))
        if not self.free(d, f, flood) or not self.free(src, f, flood):
            return False
        p = self.chance_of_match(f, src, d)
        if (hard and p < 0.005) or (not hard and p >= 0.002):
            return False                      # hard = small counts, easily a coincidence
        real = [self.counts[(d, f, x)] for x in DISEASES]
        copied = [self.counts[(src, f, x)] for x in DISEASES]
        for x, v in zip(DISEASES, copied):
            self.counts[(d, f, x)] = v
        self.busy[(d, f)] = "ghost_data"
        self.busy[(src, f)] = "ghost_source"
        show = lambda vals: ", ".join(f"{x}={v}" for x, v in zip(DISEASES, vals))
        self.label(d, f, "ALL", "ghost_data",
                   f"all 3 counts copied from {src} ({show(copied)}); real values would have been "
                   f"{show(real)}; chance of such a match {p:.4f}", "hard" if hard else "normal")
        return True

    def looks_copied(self, d, f):
        """True if all 3 counts equal one of the 7 days before (by chance or not)."""
        today = [self.counts[(d, f, x)] for x in DISEASES]
        return any(self.present(d - timedelta(k), f) and d - timedelta(k) >= START and
                   today == [self.counts[(d - timedelta(k), f, x)] for x in DISEASES]
                   for k in range(1, 8))

    def late(self, flood, note=""):
        f, d = self.rng.choice(sorted(FAC)), self.pick_day()
        if not self.free(d, f, flood) or self.looks_copied(d, f):
            return False
        self.mark_late(d, f, note)
        return True

    def mark_late(self, d, f, note=""):
        k = self.rng.randint(1, 2)
        self.reported[(d, f)] = self.time_on(d + timedelta(k), 8, 16)
        self.busy[(d, f)] = "late_report"
        self.label(d, f, "ALL", "late_report",
                   f"{note}report for {d} received {k} day(s) late, reported_at {self.reported[(d, f)]}")

    def missing(self, flood, note=""):
        f, d = self.rng.choice(sorted(FAC)), self.pick_day()
        if not self.free(d, f, flood):
            return False
        self.mark_missing(d, f, note)
        return True

    def mark_missing(self, d, f, note=""):
        del self.reported[(d, f)]
        self.busy[(d, f)] = "missing_report"
        self.label(d, f, "ALL", "missing_report", f"{note}no report received for any disease on this day")

    # ---------- whole dataset ----------
    def build(self):
        self.base()
        fl = "E1 flood Pishin: "
        # 1. problems inside the flood, then flood reporting trouble
        for _ in range(N_FLOOD["outbreak"]):
            self.tries(self.outbreak, True, 3.0, 1, FLOOD_START, FLOOD_END - timedelta(3), fl)
        for _ in range(N_FLOOD["typing_error"]):
            self.tries(self.typing_error, True)
        for _ in range(N_FLOOD["ghost_data"]):
            self.tries(self.ghost, True)
        for d in DAYS:
            for f in sorted(FAC):
                if in_flood(d, f) and (d, f) not in self.busy:
                    r = self.rng.random()
                    if r < FLOOD_MISSING:
                        self.mark_missing(d, f, fl)
                    elif r < FLOOD_MISSING + FLOOD_LATE and not self.looks_copied(d, f):
                        self.mark_late(d, f, fl)
        # 2. hard cases in the normal period
        mild = "mild x2.2 (alerts under R1 2.0x, not under R2 2.5x): "
        for lo, hi in [(date(2026, 3, 10), date(2026, 3, 25))] * 2 + [(date(2026, 4, 1), date(2026, 4, 20))] * 2:
            self.tries(self.outbreak, False, 2.2, 1, lo, hi, mild, True)
        for _ in range(N_HARD["typing_error"]):
            self.tries(self.typing_error, False, True)
        for _ in range(N_HARD["ghost_data"]):
            self.tries(self.ghost, False, True)
        # 3. normal cases in the normal period
        for _ in range(N_NORMAL["outbreak"] - N_HARD["outbreak"]):
            self.tries(self.outbreak, False)
        for _ in range(N_NORMAL["typing_error"] - N_HARD["typing_error"]):
            self.tries(self.typing_error, False)
        for _ in range(N_NORMAL["ghost_data"] - N_HARD["ghost_data"]):
            self.tries(self.ghost, False)
        for _ in range(N_NORMAL["late_report"]):
            self.tries(self.late, False)
        for _ in range(N_NORMAL["missing_report"]):
            self.tries(self.missing, False)
        # 4. look-alikes: label them so false alarms can be counted
        self.lookalikes()
        self.natural_spikes()

    def present(self, d, f):
        return (d, f) in self.reported

    def lookalikes(self):
        for f in sorted(FAC):
            for d in DAYS:
                if self.busy.get((d, f), "ghost_source") != "ghost_source" or not self.present(d, f):
                    continue
                today = [self.counts[(d, f, x)] for x in DISEASES]
                for k in range(1, 8):
                    src = d - timedelta(k)
                    if src >= START and self.present(src, f) and \
                            today == [self.counts[(src, f, x)] for x in DISEASES]:
                        p = self.chance_of_match(f, src, d)
                        self.label(d, f, "ALL", "no_problem",
                                   f"look-alike: counts match {src} by chance (chance {p:.4f}); not copied",
                                   "lookalike")
                        self.busy[(d, f)] = "lookalike"
                        break

    def natural_spikes(self):
        for d in DAYS:
            for f in sorted(FAC):
                if self.busy.get((d, f)) == "ghost_data" or not self.present(d, f):
                    continue
                for x in DISEASES:
                    if (d, f, x) in self.planted:
                        continue
                    past = [self.counts[(d - timedelta(k), f, x)] for k in range(1, 15)
                            if self.present(d - timedelta(k), f)]
                    if len(past) < 7:
                        continue
                    avg = sum(past) / len(past)
                    if avg >= 2 and self.counts[(d, f, x)] >= 2.5 * avg:
                        self.label(d, f, x, "no_problem",
                                   f"natural spike: {self.counts[(d, f, x)]} vs 14-day average "
                                   f"{avg:.1f} (x{self.counts[(d, f, x)] / avg:.1f}); random variation",
                                   "natural_spike")

    # ---------- output ----------
    def write(self, out):
        out = Path(out)
        out.mkdir(parents=True, exist_ok=True)
        with open(out / "facilities.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["facility_id", "name", "district", "type", "neighbours", "private"])
            w.writerows(FACILITIES)
        with open(out / "daily_counts.csv", "w", newline="") as fh:
            w = csv.writer(fh)
            w.writerow(["date", "facility_id", "disease", "count", "reported_at"])
            for d in DAYS:
                for f in sorted(FAC):
                    if self.present(d, f):
                        for x in DISEASES:
                            w.writerow([d.isoformat(), f, x, self.counts[(d, f, x)], self.reported[(d, f)]])
        self.labels.sort(key=lambda r: (r["date"], r["facility_id"], r["disease"]))
        with open(out / "labels.csv", "w", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=["case_id", "date", "facility_id", "disease",
                                               "problem", "details", "difficulty"])
            w.writeheader()
            for i, r in enumerate(self.labels, 1):
                w.writerow({"case_id": f"C{i:03d}", **r})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/synthetic")
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    g = Generator(args.seed)
    g.build()
    g.write(args.out)
    from collections import Counter
    print(f"rows: {sum(1 for k in g.reported) * 3}")
    for (p, diff), n in sorted(Counter((l['problem'], l['difficulty']) for l in g.labels).items()):
        print(f"{p:<15} {diff:<14} {n}")


if __name__ == "__main__":
    main()
