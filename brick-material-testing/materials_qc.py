"""Reproducible, local analysis of masonry test CSVs."""
from __future__ import annotations

import argparse
import csv
from collections import defaultdict
from math import isfinite, sqrt
from pathlib import Path
from statistics import mean, stdev

from scipy.stats import t as student_t


KEY = ["group", "batch_id", "specimen_id", "age_days"]
FIELDS = {
    "density": ["mass_kg", "length_mm", "width_mm", "height_mm"],
    "compression": ["peak_load_kn", "bearing_length_mm", "bearing_width_mm"],
    "corrected": ["shrinkage_mm_per_m"],
    "comparator": ["initial_mm", "final_mm", "gauge_length_mm"],
    "reference-bar": ["initial_mm", "final_mm", "initial_reference_mm",
                      "final_reference_mm", "gauge_length_mm"],
}


def number(row, name, *, positive=False):
    try:
        value = float(row[name])
    except (TypeError, ValueError):
        raise ValueError(f"{name} must be numeric") from None
    if not isfinite(value) or (positive and value <= 0):
        raise ValueError(f"{name} must be finite" + (" and positive" if positive else ""))
    return value


def density(mass_kg, length_mm, width_mm, height_mm):
    """Bulk density in kg/L, using the measured volume at the test age."""
    return mass_kg * 1_000_000 / (length_mm * width_mm * height_mm)


def compression(load_kn, length_mm, width_mm, factor=1.0):
    """Peak compressive stress in MPa; optional multiplier from test method."""
    return 1000 * load_kn / (length_mm * width_mm) * factor


def shrinkage(initial_mm, final_mm, gauge_mm, *, drift_mm=0.0, bridge_mm=0.0,
              reference_bar=False):
    """Positive means contraction. Bridge is a signed offset to subtract."""
    final = final_mm - bridge_mm
    drift = drift_mm - bridge_mm if reference_bar else 0.0
    return (initial_mm - (final + drift)) * 1000 / gauge_mm


def load_measurements(path, test, method="corrected", adjusted=False):
    mode = method if test == "shrinkage" else test
    fields = FIELDS[mode] + (["strength_factor"] if adjusted else [])
    seen, values, skipped = set(), [], []
    with Path(path).open(newline="", encoding="utf-8-sig") as fp:
        reader = csv.DictReader(fp)
        headers = reader.fieldnames or []
        if len(headers) != len(set(headers)):
            raise ValueError("duplicate CSV column names")
        missing = set(KEY + fields).difference(headers)
        if missing:
            raise ValueError(f"missing columns: {', '.join(sorted(missing))}")
        for raw in reader:
            line = reader.line_num
            try:
                if None in raw or any(v is None for v in raw.values()):
                    raise ValueError("row does not have the same number of fields as the header")
                r = {k: v.strip() for k, v in raw.items()}
                if not all(r[k] for k in KEY[:3]):
                    raise ValueError("group, batch_id and specimen_id cannot be blank")
                age = number(r, "age_days")
                if age < 0 or not age.is_integer():
                    raise ValueError("age_days must be a nonnegative integer")
                key = (r["group"], r["batch_id"], r["specimen_id"], int(age))
                if key in seen:
                    raise ValueError(f"duplicate measurement key {key}")
                seen.add(key)
                status = r.get("status", "").lower()
                if status not in {"", "complete", "scheduled", "exclude"}:
                    raise ValueError("status must be complete, scheduled, exclude or blank")
                if status == "exclude" and not r.get("note"):
                    raise ValueError("excluded rows require a note")
                unit = (r.get("brick_id") or r["specimen_id"]) if test == "compression" else r["specimen_id"]
                item = dict(zip(KEY, key)) | {"unit_id": unit, "source_row": line}
                if status in {"scheduled", "exclude"}:
                    skipped.append(item | {"reason": status, "note": r.get("note", "")})
                    continue
                if not any(r[f] for f in FIELDS[mode]) and not status:
                    skipped.append(item | {"reason": "blank measurements", "note": r.get("note", "")})
                    continue
                if mode == "density":
                    val = density(*(number(r, f, positive=True) for f in fields))
                elif mode == "compression":
                    val = compression(*(number(r, f, positive=True) for f in fields))
                elif mode == "corrected":
                    val = number(r, "shrinkage_mm_per_m")
                else:
                    epoch = r.get("crosses_calibration", "").lower()
                    if epoch not in {"", "yes", "no"}:
                        raise ValueError("crosses_calibration must be yes, no or blank")
                    if epoch == "yes" and not r.get("bridge_mm"):
                        raise ValueError("cross-calibration rows require an explicit bridge_mm")
                    if r.get("bridge_mm") and epoch != "yes":
                        raise ValueError("set crosses_calibration=yes to apply bridge_mm")
                    bridge = number(r, "bridge_mm") if r.get("bridge_mm") else 0.0
                    ref = mode == "reference-bar"
                    drift = (number(r, "final_reference_mm") - number(r, "initial_reference_mm")
                             if ref else 0.0)
                    val = shrinkage(number(r, "initial_mm"), number(r, "final_mm"),
                                    number(r, "gauge_length_mm", positive=True),
                                    drift_mm=drift, bridge_mm=bridge, reference_bar=ref)
                if not isfinite(val):
                    raise ValueError("calculated value is not finite")
                values.append(item | {"value": val})
            except (ValueError, ZeroDivisionError, OverflowError) as e:
                raise ValueError(f"{path}:{line}: {e}") from e
    if not values:
        raise ValueError(f"{path}: no completed measurements")
    return values, skipped


def aggregate(values):
    """Average pieces within a physical unit, then units within a batch."""
    pieces = defaultdict(list)
    for r in values:
        pieces[r["group"], r["batch_id"], r["unit_id"], r["age_days"]].append(r["value"])
    units = {k: mean(v) for k, v in pieces.items()}
    buckets = defaultdict(list)
    for (g, b, u, age), value in units.items():
        buckets[g, b, age].append(value)
    batches = {k: mean(v) for k, v in buckets.items()}
    batch_rows = [
        {"group": g, "batch_id": b, "age_days": a, "n_units": len(buckets[g, b, a]), "mean": v}
        for (g, b, a), v in sorted(batches.items())
    ]
    combined = defaultdict(list)
    for (g, _, a), v in batches.items():
        combined[g, a].append(v)
    summary = [
        {"group": g, "age_days": a, "n_batches": len(v), "mean": mean(v),
         "sd": stdev(v) if len(v) > 1 else None}
        for (g, a), v in sorted(combined.items())
    ]
    return units, batches, batch_rows, summary


def compare_ages(units, batches, pairs, destructive=False):
    """Two-sided paired tests at batch level, with Holm adjustment."""
    result = []
    for group in sorted({g for g, _, _ in batches}):
        for age1, age2 in pairs:
            diffs = defaultdict(list)
            if destructive:
                for (g, b, age), first in batches.items():
                    if g == group and age == age1 and (g, b, age2) in batches:
                        diffs[b].append(batches[g, b, age2] - first)
            else:
                for (g, b, u, age), first in units.items():
                    if g == group and age == age1 and (g, b, u, age2) in units:
                        diffs[b].append(units[g, b, u, age2] - first)
            d = [mean(v) for v in diffs.values()]
            n = len(d)
            change = mean(d) if n else None
            p = low = high = None
            if n >= 2:
                se = stdev(d) / sqrt(n)
                if se > 0:
                    p = float(2 * student_t.sf(abs(change / se), n - 1))
                    half = float(student_t.ppf(.975, n - 1) * se)
                    low, high = change - half, change + half
            result.append({"group": group, "age_from": age1, "age_to": age2,
                           "n_batches": n, "mean_change": change, "ci95_low": low,
                           "ci95_high": high, "p_raw": p, "p_holm": None})
    valid = sorted((r for r in result if r["p_raw"] is not None), key=lambda r: r["p_raw"])
    running = 0.0
    for i, row in enumerate(valid):
        running = max(running, min(1.0, row["p_raw"] * (len(valid) - i)))
        row["p_holm"] = running
    return result


def write_csv(path, rows, fields):
    with path.open("w", newline="", encoding="utf-8") as fp:
        writer = csv.DictWriter(fp, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def plot(summary, test, unit, path):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib import pyplot as plt

    titles = {"density": "Bulk density", "shrinkage": "Drying contraction",
              "compression": "Compressive strength"}
    fig, ax = plt.subplots(figsize=(9, 5.2), layout="constrained")
    for group in sorted({r["group"] for r in summary}):
        rows = [r for r in summary if r["group"] == group]
        ages = [r["age_days"] for r in rows]
        vals = [r["mean"] for r in rows]
        line, = ax.plot(ages, vals, "o-", label=group)
        with_sd = [r for r in rows if r["sd"] is not None]
        if with_sd:
            ax.errorbar([r["age_days"] for r in with_sd], [r["mean"] for r in with_sd],
                        yerr=[r["sd"] for r in with_sd], fmt="none", capsize=3,
                        color=line.get_color(), alpha=.65)
    if test == "shrinkage":
        ax.axhline(0, color=".45", lw=.8)
    ax.set(title=f"{titles[test]} by test age", xlabel="Test age (days)",
           ylabel=f"{titles[test]} ({unit})")
    ax.grid(axis="y", alpha=.25)
    ax.legend(title="Mean ± 1 SD across batches", frameon=False)
    ax.spines[["top", "right"]].set_visible(False)
    fig.savefig(path, dpi=160)
    plt.close(fig)


def age_pair(text):
    try:
        a, b = map(int, text.split(":"))
        if 0 <= a < b:
            return a, b
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("use AGE1:AGE2 with 0 <= AGE1 < AGE2")


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("test", choices=["density", "shrinkage", "compression"])
    p.add_argument("csv", type=Path, help="Input CSV (see README)")
    p.add_argument("--out", type=Path, required=True, help="New output directory")
    p.add_argument("--method", choices=["corrected", "comparator", "reference-bar"],
                   help="Required for shrinkage; selects the CSV input convention")
    p.add_argument("--adjusted-strength", action="store_true",
                   help="Apply the user-supplied strength_factor column")
    p.add_argument("--compare", action="append", type=age_pair, default=[], metavar="AGE1:AGE2")
    args = p.parse_args(argv)
    if bool(args.method) != (args.test == "shrinkage"):
        p.error("--method is required for shrinkage only")
    if args.adjusted_strength and args.test != "compression":
        p.error("--adjusted-strength applies only to compression")
    try:
        data, skipped = load_measurements(args.csv, args.test, args.method, args.adjusted_strength)
        units, batches, batch_rows, summary = aggregate(data)
        pairs = list(dict.fromkeys(args.compare))
        comparisons = compare_ages(units, batches, pairs, args.test == "compression")
        args.out.mkdir(parents=True, exist_ok=False)
        unit = {"density": "kg/L", "compression": "MPa", "shrinkage": "mm/m"}[args.test]
        metric = ("adjusted_strength" if args.adjusted_strength else
                  "load_over_bearing_area" if args.test == "compression" else
                  f"shrinkage_{args.method}" if args.test == "shrinkage" else args.test)
        for rows in [data, batch_rows, summary, comparisons]:
            for r in rows:
                r.update(unit=unit, metric=metric)
        write_csv(args.out / "measurements.csv", data, KEY + ["unit_id", "source_row", "value", "unit", "metric"])
        write_csv(args.out / "excluded_rows.csv", skipped, KEY + ["unit_id", "source_row", "reason", "note"])
        write_csv(args.out / "batch_means.csv", batch_rows,
                  ["group", "batch_id", "age_days", "n_units", "mean", "unit", "metric"])
        write_csv(args.out / "summary.csv", summary,
                  ["group", "age_days", "n_batches", "mean", "sd", "unit", "metric"])
        write_csv(args.out / "age_comparisons.csv", comparisons,
                  ["group", "age_from", "age_to", "n_batches", "mean_change",
                   "ci95_low", "ci95_high", "p_raw", "p_holm", "unit", "metric"])
        plot(summary, args.test, unit, args.out / "trend.png")
    except (ValueError, OSError) as e:
        p.exit(2, f"Error: {e}\n")
    print(f"{len(data)} measurements; {len(skipped)} skipped rows; outputs: {args.out}")


if __name__ == "__main__":
    main()
