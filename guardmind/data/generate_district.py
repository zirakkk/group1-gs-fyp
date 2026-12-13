"""A second, different district for testing whether skills travel (data v3, district B).

Reuses Gul's v2 generator with other facilities and other normal levels:
"Zhob" is a smaller, high-malaria district with low counts (all invented, not real figures).
Its own flood (E1) is in Zhob, 1-15 June. Same seed gives the same files.

Run:  python -m guardmind.data.generate_district --out data/district_zhob
"""
import argparse
from pathlib import Path

from guardmind.data import generate_synthetic as g

SEED = 2027
FACILITIES = [
    ("F101", "Zhob DHQ", "Zhob", "RHC", "F102;F103;F104", "no"),
    ("F102", "Zhob BHU A", "Zhob", "BHU", "F101;F103", "no"),
    ("F103", "Zhob BHU B", "Zhob", "BHU", "F101;F102;F105", "no"),
    ("F104", "Zhob RHC A", "Zhob", "RHC", "F101;F105;F106", "no"),
    ("F105", "Zhob BHU C", "Zhob", "BHU", "F103;F104;F106", "yes"),
    ("F106", "Zhob BHU D", "Zhob", "BHU", "F104;F105", "no"),
]
# (Diarrhoea, Malaria, Measles): malaria is the biggest disease here, measles is rare
LEVELS = {"F101": (9, 14, 1.5), "F102": (4, 8, 1), "F103": (5, 7, 1),
          "F104": (11, 16, 2), "F105": (3.5, 6, 1), "F106": (6, 10, 1.5)}
RULES = """version,valid_from,valid_to,emergency,emergency_type,area,change
R1,2026-01-01,2026-03-31,no,,all,Baseline rules: outbreak alert when a facility's count is at least 2.0x its 14-day average for 2 days in a row; a report is late if received after the end of its report day
R2,2026-04-01,,no,,all,Outbreak alert threshold raised from 2.0x to 2.5x the 14-day average (still 2 days in a row); valid_to blank means still in force
E1,2026-06-01,2026-06-15,yes,flood,Zhob,Flood emergency in Zhob district only: many more late and missing reports expected; R2 thresholds otherwise stay in force
"""


def use_district():
    """Point the v2 generator at the Zhob facilities (it reads these module settings)."""
    g.FACILITIES, g.LEVELS, g.FLOOD_AREA = FACILITIES, LEVELS, "Zhob"
    g.FAC = {f[0]: f for f in FACILITIES}
    g.NEIGHBOURS = {f[0]: f[4].split(";") for f in FACILITIES}
    g.DISTRICT = {f[0]: f[2] for f in FACILITIES}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="data/district_zhob")
    ap.add_argument("--seed", type=int, default=SEED)
    args = ap.parse_args()
    use_district()
    gen = g.Generator(args.seed)
    gen.build()
    gen.write(args.out)
    (Path(args.out) / "rules.csv").write_text(RULES)
    from collections import Counter
    print(f"rows: {sum(1 for _ in gen.reported) * 3}")
    for p, n in sorted(Counter(lab["problem"] for lab in gen.labels).items()):
        print(f"{p:<15} {n}")


if __name__ == "__main__":
    main()
