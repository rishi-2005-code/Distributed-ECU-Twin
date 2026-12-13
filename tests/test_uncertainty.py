import unittest

import numpy as np

from lab.life import bands, evaluate, quantile, split, synthetic


class Uncertainty(unittest.TestCase):
    def test_calibration(self):
        # With 12 calibration histories the 90% finite-sample rank is 12.
        self.assertEqual(quantile(list(range(12))), 11)
        with self.assertRaises(ValueError):
            quantile([1.0] * 8)
        lo, hi = bands(np.array([1, 10]), np.array([2, 1]), 2)
        np.testing.assert_array_equal(lo, [0, 8])
        np.testing.assert_array_equal(hi, [5, 12])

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
