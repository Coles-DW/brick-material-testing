import csv
import tempfile
import unittest
from pathlib import Path

from make_demo_data import generate
from materials_qc import aggregate, compare_ages, compression, density, load_measurements, main, shrinkage


class MaterialsQC(unittest.TestCase):
    def test_units_and_signs(self):
        self.assertAlmostEqual(density(3, 300, 100, 50), 2)
        self.assertAlmostEqual(compression(100, 200, 100), 5)
        self.assertAlmostEqual(compression(100, 200, 100, .8), 4)
        self.assertAlmostEqual(shrinkage(-1.2, -1.3, 250), .4)
        self.assertAlmostEqual(shrinkage(-1.2, -1.1, 250), -.4)
        self.assertAlmostEqual(shrinkage(1, 1.1, 250, bridge_mm=.2), .4)
        self.assertAlmostEqual(shrinkage(1, 1.1, 250, drift_mm=.2,
                                         bridge_mm=.2, reference_bar=True), .4)

    def test_batch_weights_and_matching(self):
        def row(batch, unit, age, value):
            return dict(group="G", batch_id=batch, unit_id=unit, age_days=age, value=value)
        d = [row("A", "split", 7, 1), row("A", "split", 7, 3), row("A", "other", 7, 6),
             row("B", "single", 7, 12), row("A", "other", 28, 8), row("B", "new", 28, 20)]
        units, batches, _, summary = aggregate(d)
        self.assertEqual(summary[0]["mean"], 8)
        r, = compare_ages(units, batches, [(7, 28)])
        self.assertEqual((r["n_batches"], r["mean_change"], r["p_raw"]), (1, 2, None))
        r, = compare_ages(units, batches, [(7, 28)], destructive=True)
        self.assertEqual((r["n_batches"], r["mean_change"]), (2, 6))
        self.assertAlmostEqual(r["p_holm"], r["p_raw"])

    def test_validation_and_audit(self):
        with tempfile.TemporaryDirectory() as temp:
            p = Path(temp) / "test.csv"
            h = "group,batch_id,specimen_id,age_days,initial_mm,final_mm,gauge_length_mm,crosses_calibration,bridge_mm,status,note\n"
            p.write_text(h + "G,A,X,7,1,0.9,250,yes,,,\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "explicit bridge"):
                load_measurements(p, "shrinkage", "comparator")
            good = "G,A,X,7,1,0.9,250,no,,,\n"
            p.write_text(h + good + good, encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "duplicate"):
                load_measurements(p, "shrinkage", "comparator")
            p.write_text(h + good + "G,A,X,28,,,,,,scheduled,\n", encoding="utf-8")
            data, skipped = load_measurements(p, "shrinkage", "comparator")
            self.assertEqual((len(data), skipped[0]["reason"]), (1, "scheduled"))

    def test_demo_end_to_end(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            generate(root / "demo")
            for test in ["density", "shrinkage", "compression"]:
                dest = root / test
                extra = ["--method", "comparator"] if test == "shrinkage" else []
                main([test, str(root / "demo" / f"{test}.csv"), "--out", str(dest),
                      "--compare", "7:28", "--compare", "28:63", *extra])
                self.assertTrue((dest / "trend.png").read_bytes().startswith(b"\x89PNG"))
                with (dest / "summary.csv").open(newline="") as fp:
                    self.assertTrue(all(int(r["n_batches"]) == 6 for r in csv.DictReader(fp)))
                with (dest / "age_comparisons.csv").open(newline="") as fp:
                    comparisons = list(csv.DictReader(fp))
                self.assertEqual(len(comparisons), 4)
                self.assertTrue(all(float(r["p_holm"]) >= float(r["p_raw"]) for r in comparisons))


if __name__ == "__main__":
    unittest.main()
