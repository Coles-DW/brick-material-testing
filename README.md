# Brick material testing

Reproducible Python workflows for **bulk density**, **drying contraction** and **compressive strength** of masonry specimens. The project demonstrates how to turn raw lab measurements into comparable batch-level results, plots and tables without counting multiple pieces from one brick as independent production batches.

The examples are entirely synthetic. No production records, private spreadsheet links, customer identifiers or credentials are included. This is a research and quality-control example, not a certification or conformity assessment.

## Run the examples

Requires Python 3.10 or later. From this directory:

```bash
python -m pip install -r requirements.txt
python make_demo_data.py --out demo_data

python materials_qc.py density demo_data/density.csv --out results/density --compare 1:7 --compare 28:63
python materials_qc.py shrinkage demo_data/shrinkage.csv --method comparator --out results/shrinkage --compare 28:63 --compare 63:91
python materials_qc.py compression demo_data/compression.csv --out results/compression --compare 7:28 --compare 28:63

python -m unittest -v
```

Use a fresh directory for each run. Input files are never edited. Store non-public CSVs in `private_data/` and keep production inputs and outputs out of the repository. The generator and example analyses do not need a spreadsheet account or network connection once dependencies are installed.

## Input format

Use clean, comma-delimited UTF-8 CSV files with a single header row. If exporting from a workbook, rename the columns to the appropriate schema below and keep the original export separately. All tests require:

| Column | Meaning |
|---|---|
| `group` | Storage or treatment category, consistently spelled |
| `batch_id` | Production batch or job identifier |
| `specimen_id` | Physical specimen or tested piece; stable across repeat measurements within a batch |
| `age_days` | Nonnegative whole number, with the same age origin within a run |

Optional `status`: `complete`, `scheduled`, `exclude`, or blank. If excluding a row, add a reason in `note`. Scheduled and excluded rows, and entirely blank measurement rows without a completion status, are logged and not analysed. Partial measurements on unflagged rows and duplicate keys stop the run with a row number. A measured zero shrinkage is valid; a missing reading is not a zero.

### Density

Add `mass_kg,length_mm,width_mm,height_mm`. Density in kg/L is measured mass divided by measured volume; the three dimensions must be from the **same specimen and measurement session**, not a fixed nominal mould volume. Use this geometry only for rectangular specimens and when the intended volume is their external rectangular volume. Multiply kg/L by 1,000 to report kg/m³.

```csv
group,batch_id,specimen_id,age_days,mass_kg,length_mm,width_mm,height_mm
Covered,DEMO-C01,D1,7,7.56,590,109,64
```

### Shrinkage

Run one measurement convention per input file. Keep different test methods, age origins and exposure regimes identifiable; do not combine their results as if they were interchangeable.

| CLI method | Additional input columns | Calculation |
|---|---|---|
| `corrected` | `shrinkage_mm_per_m` | Uses the supplied signed value without applying another correction |
| `comparator` | `initial_mm,final_mm,gauge_length_mm` | `1000 × (initial − final) / gauge length` |
| `reference-bar` | Comparator columns plus `initial_reference_mm,final_reference_mm` | `1000 × [initial − (final + dZ)] / gauge length`, with `dZ = final reference − initial reference` |

Use the verified gauge length in mm. Repeat the original baseline reading on each row for that specimen. Only insert a baseline zero when it genuinely represents a baseline observation. The script uses the convention **positive = contraction, negative = expansion**; verify that this agrees with your instrument orientation and input sign. It retains negative results for inspection.

Optional raw-reading columns: `crosses_calibration` (`yes` or `no`) and `bridge_mm`. A flagged cross-calibration row requires an explicit signed offset, including an explicit zero if justified. The script subtracts the offset from the final specimen reading and, in reference-bar mode, from the final reference reading as well. This implements one explicit convention, **not a universal calibration correction**. Confirm it for your instrument and method; if a different correction is required, apply it separately and use `corrected` mode. No calibration dates, offsets or fixed gauge lengths are built in.

```csv
group,batch_id,specimen_id,age_days,initial_mm,final_mm,gauge_length_mm
Covered,DEMO-C01,SH1,28,-1.200,-1.325,250
```

### Compressive strength

Add `peak_load_kn,bearing_length_mm,bearing_width_mm`. The default converts peak load from kN to N and divides by the measured rectangular bearing area in mm² to give MPa. Treat this as **load-over-area stress**, not automatically a geometry-adjusted or certified strength.

If two cut pieces came from one brick, give each a distinct `specimen_id` and enter the same optional `brick_id` for both. Averages are taken across the pieces before that brick counts toward its batch mean. Use a distinct `brick_id` for each physical brick. If there is one row per physical brick, `brick_id` can be left out.

Pass `--adjusted-strength` to multiply each raw stress by its validated, positive `strength_factor`. This flag requires the factor on every completed row. The project does not select geometry factors, net area conventions, acceptance thresholds or standard-specific rules for you. The demo factor is illustrative.

```csv
group,batch_id,specimen_id,age_days,peak_load_kn,bearing_length_mm,bearing_width_mm,brick_id
Covered,DEMO-C01,BR-28-1A,28,175,200,108,BR-28-1
Covered,DEMO-C01,BR-28-1B,28,180,200,108,BR-28-1
```

## Read the outputs

| Output | Contents |
|---|---|
| `trend.png` | Mean at each measured age by group, with ±1 sample SD across independent batches when available |
| `measurements.csv` | Calculated value per accepted source row, including its original CSV row number |
| `excluded_rows.csv` | Audit of skipped rows and reasons |
| `batch_means.csv` | One mean per group, batch and age, with physical unit count |
| `summary.csv` | Equal-weight batch means by group and age, with SD and batch count |
| `age_comparisons.csv` | Optional within-group age contrasts: later minus earlier, matched batch count, unadjusted 95% CI, raw and Holm-adjusted p-values |

For density and shrinkage, age contrasts pair the **same specimens** first and then average their changes within each batch. Compression is destructive, so the contrasts pair **batch means**, not individual bricks. Comparisons use two-sided paired t-tests on independent batch changes, with Holm adjustment across all estimable comparisons requested in one run. P-values and intervals are left blank when there are fewer than two matched batches or zero variation. Inference is exploratory when few batches are available or the distributional assumptions are doubtful.

Batch coverage can change at different ages: check `n_batches` and use matched contrasts for claims about change. A non-significant result does not establish equivalence or a plateau. The script does not test differences between storage groups or automatically discard numerical outliers.

## Project files

- `materials_qc.py`: validation, formulas, batch aggregation, statistical contrasts and plots
- `make_demo_data.py`: deterministic generator for public, synthetic examples
- `test_materials_qc.py`: formula, sign, calibration, aggregation and end-to-end tests
- `.github/workflows/tests.yml`: runs the tests on pushes and pull requests

Suggested repository name: `brick-material-testing`.
