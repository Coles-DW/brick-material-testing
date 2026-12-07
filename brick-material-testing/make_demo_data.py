"""Generate fully synthetic inputs; no production data or job IDs."""
from pathlib import Path
import argparse
import csv
import random


def generate(out):
    out.mkdir(parents=True, exist_ok=False)
    rng = random.Random(84)
    rows = {key: [] for key in ("density", "compression", "shrinkage")}
    for group, prefix in [("Covered", "C"), ("Uncovered", "U")]:
        for b in range(1, 7):
            batch = f"DEMO-{prefix}{b:02}"
            shift = rng.uniform(-1, 1)
            for i in range(1, 4):
                for age in (1, 7, 28, 63):
                    if group == "Uncovered" and b == 6 and i == 2 and age == 63:
                        continue  # deliberately missing repeat
                    key = dict(group=group, batch_id=batch, specimen_id=f"D{i}", age_days=age)
                    length, width, height = 589 + .3 * i, 109 + shift, 64 + i * .15
                    rho = {1: 1.91, 7: 1.84, 28: 1.82, 63: 1.81}[age] + .025 * shift + rng.gauss(0, .009)
                    mass = rho * length * width * height / 1_000_000
                    rows["density"].append(key | dict(mass_kg=round(mass, 4), length_mm=length,
                                                      width_mm=width, height_mm=height))
                    strength = {1: 2.2, 7: 5.8, 28: 8.1, 63: 8.5}[age] + .6 * shift
                    for side in ("A", "B"):
                        brick = f"BR-{age}-{i}"
                        load = (strength + rng.gauss(0, .25)) * 200 * 108 / 1000
                        rows["compression"].append(key | dict(specimen_id=brick + side, brick_id=brick,
                            peak_load_kn=round(load, 3), bearing_length_mm=200, bearing_width_mm=108,
                            strength_factor=.75))
                initial = -1.25 + i * .03
                for age in (1, 7, 28, 63, 91, 105):
                    key = dict(group=group, batch_id=batch, specimen_id=f"SH{i}", age_days=age)
                    movement = {1: 0, 7: .22, 28: .49, 63: .68, 91: .72, 105: .75}[age]
                    if age != 1:
                        movement += .08 * shift + rng.gauss(0, .04)
                        if group == "Uncovered" and age == 28:
                            movement -= .09
                    rows["shrinkage"].append(key | dict(initial_mm=initial,
                        final_mm=round(initial - movement * .25, 5), gauge_length_mm=250))
    for test, data in rows.items():
        with (out / f"{test}.csv").open("w", newline="", encoding="utf-8") as fp:
            writer = csv.DictWriter(fp, fieldnames=list(data[0]))
            writer.writeheader()
            writer.writerows(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=Path("demo_data"))
    generate(parser.parse_args().out)
