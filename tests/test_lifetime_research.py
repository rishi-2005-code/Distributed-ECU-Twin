import importlib.util
import json
import unittest

from lab import life
from lab.data import ROOT


class Comparison(unittest.TestCase):
    def test_report_identifies_source_and_accounts_for_all_contributions(self):
        v = json.loads((ROOT / "reports/fleet-models.json").read_text())
        self.assertEqual(v["source"], "synthetic")
        self.assertEqual(v["counts"]["test"], 12)
        self.assertIsNone(v["survival_forest_at_eighth_observation"]["2160"])
        row = v["eighth_observation_attribution"]
        self.assertAlmostEqual(
            row["reference_h"] + sum(row["contributions_h"].values()),
            row["prediction_h"],
            places=3,
        )

    @unittest.skipUnless(
        importlib.util.find_spec("sksurv") and importlib.util.find_spec("torch"),
        "optional research environment",
    )
    def test_prefix_censor_and_end_to_end(self):
        import torch

        from research.lifetime import loss, run, samples

        units = life.synthetic(count=2)
        x, y, event = samples(units)["demo-00"]
        self.assertTrue(event)
        units["demo-00"][8:, 1:4] *= 2
        units["demo-00"][-1, -1] = 0
        a, b, event = samples(units)["demo-00"]
        self.assertFalse(event)
        self.assertTrue((x[0] == a[0]).all())
        self.assertEqual(b[0], y[0])
        self.assertEqual(
            loss(
                torch.tensor([2.0, 3.0, 4.0]),
                torch.tensor([3.0, 2.0, 3.0]),
                torch.tensor([False, False, True]),
                torch.ones(3),
            ).item(),
            torch.tensor(2 / 3).item(),
        )
        units["same"] = units["demo-00"]
        with self.assertRaises(ValueError):
            samples(units)
        self.assertEqual(run(epochs=1)["counts"]["test_failures"], 12)
