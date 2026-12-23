import copy
import unittest

from lab.water import model, twin
from lab.works.report import analyze


class Water(unittest.TestCase):
    def test_exercises(self):
        for x in twin.library():
            r = x["result"]
            self.assertEqual(
                r["diagnosis"]["state"],
                "Matched" if x["mode"] == "Healthy" else "Inspect",
            )
            if x["mode"] == "Combined":
                self.assertEqual(len(r["diagnosis"]["hypotheses"]), 2)
            for point in x["trace"]:
                self.assertLess(point["hydraulic_w"], 1000 * point["kw"])
            self.assertLessEqual(*r["life"]["sensitivity_h"][::2])

    def test_inverse(self):
        c = twin.curve()
        for speed in [0.72, 0.84, 0.97]:
            r = model.inverse(c, 2900 * speed, 0.005 + 0.0376 * speed**3)
            self.assertAlmostEqual(r["estimated_m3h"], 1.2 * speed)
        for speed, kw in [(40, 0.03), (2500, 0.2), (2900, 0.005)]:
            self.assertEqual(model.inverse(c, speed, kw)["status"], "Withheld")
        c["map"][2]["kw"] = 0.021
        with self.assertRaises(ValueError):
            model.inverse(c, 2900, 0.04)

    def test_separation(self):
        p = twin.packet()
        a = analyze(dict(origin="import", pump_twin=p))
        p["measurement"]["flow_m3h"] = 1e4
        b = model.study(p)
        self.assertEqual(b["diagnosis"]["state"], "Withheld")
        self.assertEqual(
            a["pump_twin"]["sensorless"]["estimated_m3h"],
            b["sensorless"]["estimated_m3h"],
        )
        x = p["baseline"]
        self.assertEqual(model.diagnose(x, dict(x, kw=0.0001))["state"], "Withheld")
        self.assertEqual(model.diagnose(dict(x, case_c=80), x)["state"], "Unresolved")
        self.assertEqual(
            model.diagnose(dict(x, case_c=80, cooling_mps=0.1), dict(x, cooling_mps=2))[
                "state"
            ],
            "Inspect",
        )
        self.assertEqual(model.diagnose(dict(x, rpm=0), x)["state"], "Withheld")
        with self.assertRaises(ValueError):
            model.diagnose(dict(x, kw=float("nan")), x)

    def test_damage(self):
        p = twin.packet()["life"]
        a = model.lifetime(**p)
        b = copy.deepcopy(p)
        b["future"][0]["load_n"] *= 2
        self.assertLess(model.lifetime(**b)["hours"], a["hours"])
        b["spec"]["bearing_used"] = 1
        self.assertEqual(model.lifetime(**b)["hours"], 0)
        p["spec"].update(horizon_h=2, bearing="roller")
        self.assertIsNone(model.lifetime(**p)["hours"])
        p["future"][0]["winding_c"] = 250
        self.assertEqual(model.lifetime(**p)["limiting"], "Winding")
        p["spec"]["bearing"] = "other"
        with self.assertRaises(ValueError):
            model.lifetime(**p)

    def test_power_features(self):
        import numpy as np

        from lab.water.cycles import features, predict

        a = np.arange(120, dtype=float).reshape(2, 60)
        np.testing.assert_allclose(features(a)[0], features(a[:1])[0])
        with self.assertRaises(ValueError):
            features(a[:, :59])
        with self.assertRaises(ValueError):
            predict(None, [10, 9])
        a[0, 0] = float("nan")
        with self.assertRaises(ValueError):
            features(a)
