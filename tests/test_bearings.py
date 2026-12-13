import json
import unittest

import numpy as np

from lab.bearings import LENGTHS, SHA256, compare, extract, snapshot
from lab.data import ROOT


class Bearings(unittest.TestCase):
    def test_readings(self):
        x = np.tile([[1.0, 3.0], [3.0, 7.0]], (16384, 1))
        np.testing.assert_allclose(snapshot(x), [1, 2, 1, 1, 1, 1])
        for invalid in [x[:-1], x * 0, x * np.nan]:
            with self.assertRaises(ValueError):
                snapshot(invalid)
        with self.assertRaises(ValueError):
            extract(ROOT / "README.md")

    def test_holdout(self):
        units = {
            f"Bearing1_{i}": np.ones((n, 6)) * i for i, n in enumerate([10, 16, 24], 1)
        }
        result = compare(units)
        row = result["folds"][0]
        self.assertEqual(row["baseline_minutes"], 10)
        self.assertEqual(row["rms_trace"][-1][0], 9)
        self.assertGreater(row["mae_minutes"], 0)

    def test_report(self):
        d = json.loads((ROOT / "reports/bearings.json").read_text())
        self.assertEqual(d["archive_sha256"], SHA256)
        self.assertEqual(
            [f["snapshots"] for f in d["folds"]],
            [n for condition in LENGTHS for n in condition],
        )
        self.assertEqual(d["snapshots"], 9216)
        self.assertEqual(
            sum(r["mae_minutes"] < r["baseline_minutes"] for r in d["folds"]), 7
        )
        for f in d["folds"]:
            self.assertEqual(f["rms_trace"][-1][0] + 1, f["snapshots"])
