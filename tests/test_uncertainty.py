import unittest

import numpy as np

from lab.life import bands, evaluate, quantile, refine, split, synthetic


class Uncertainty(unittest.TestCase):
    def test_calibration(self):
        # With 12 calibration histories the 90% finite-sample rank is 12.
        self.assertEqual(quantile(list(range(12))), 11)
        with self.assertRaises(ValueError):
            quantile([1.0] * 8)
        lo, hi = bands(np.array([1, 10]), np.array([2, 1]), 2)
        np.testing.assert_array_equal(lo, [0, 8])
        np.testing.assert_array_equal(hi, [5, 12])

    def test_no_future_leakage_and_disagreement(self):
        t = np.array([0.0, 10.0, 20.0, 30.0])
        mean = np.array([100.0, 90.0, 80.0, 500.0])
        scale = np.array([5.0, 20.0, 30.0, 10.0])
        lo, hi, conflict = refine(t, mean, scale, 1)
        np.testing.assert_array_equal(lo[:3], [95, 85, 75])
        np.testing.assert_array_equal(hi[:3], [105, 95, 85])
        np.testing.assert_array_equal(conflict, [False, False, False, True])
        for n in range(1, len(t) + 1):
            prefix = refine(t[:n], mean[:n], scale[:n], 1)
            for actual, expected in zip(prefix, (lo, hi, conflict), strict=True):
                np.testing.assert_array_equal(actual, expected[:n])

    def test_refinement_preserves_consistent_lifetimes(self):
        rng = np.random.default_rng(3)
        t = np.arange(0, 1000, 10)
        y = 1000 - t
        scale = rng.uniform(1, 150, len(t))
        m = np.maximum(0, y + rng.uniform(-0.99, 0.99, len(t)) * scale)
        raw_low, raw_high = bands(m, scale, 1)
        lo, hi, conflict = refine(t, m, scale, 1)
        self.assertFalse(conflict.any())
        self.assertTrue(np.all((lo <= y) & (y <= hi)))
        self.assertTrue(np.all((lo <= m) & (m <= hi)))
        self.assertTrue(np.all((raw_low <= lo) & (hi <= raw_high)))

    def test_whole_histories(self):
        fit, cal, test = split(synthetic())
        self.assertEqual([len(fit), len(cal), len(test)], [36, 12, 12])
        self.assertEqual(len(set(fit + cal + test)), 60)
        report = evaluate(audit=True)
        self.assertLess(report["asset_mean_mae_h"], 114.4)
        self.assertGreater(report["test_assets_fully_covered"], 8)
        audit = report["independent_audit"]
        self.assertEqual(audit["test_assets"], 300)
        self.assertGreaterEqual(audit["complete_coverage"], 0.90)
        self.assertGreater(audit["mean_interval_width_h"], 0)
        check = report["confirmation"]
        self.assertEqual(check["test_assets"], 1000)
        self.assertGreaterEqual(check["complete_coverage"], 0.90)
        self.assertLessEqual(
            check["test_assets_fully_covered"] + check["assets_with_conflict"], 1000
        )
        for run in (report, audit, check):
            self.assertLess(
                run["mean_interval_width_h"], run["mean_width_before_refinement_h"]
            )
