import tempfile
import unittest
from pathlib import Path

import numpy as np

from lab.fleet.demo import demo
from lab.fleet.power import meter


class Meter(unittest.TestCase):
    def test_simultaneous_phases(self):
        t = np.arange(5000) / 5000
        w = 2 * np.pi * 50 * t[:, None] + np.array([0, -1, 1]) * 2 * np.pi / 3
        volts = np.sqrt(2) * 230 * np.cos(w)
        amps = np.sqrt(2) * 5 * (np.cos(w - np.arccos(0.8)) + 0.1 * np.cos(5 * w))
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "test.csv"

            def run(t, v, i):
                np.savetxt(
                    path,
                    np.column_stack((t, v, i)),
                    header="s,va,vb,vc,ia,ib,ic",
                    delimiter=",",
                    comments="",
                )
                return meter(path)

            result = run(t, volts, amps)
            for key, value in dict(
                kw=2.76,
                kvar=2.07,
                pf=0.8 / np.sqrt(1.01),
                thd_pct=10,
                voltage_thd_pct=0,
                volts=230,
                seconds=1,
            ).items():
                self.assertAlmostEqual(result[key], value, places=5)
            volts[:, 0] *= 0.9
            self.assertGreater(run(t, volts, amps)["voltage_imbalance_pct"], 6)
            with self.assertRaises(ValueError):
                run(t[:-1], volts[:-1], amps[:-1])
            with self.assertRaises(ValueError):
                run(t, volts, -amps)
            amps[:, 2] = 0
            with self.assertRaises(ValueError):
                run(t, volts, amps)

    def test_constrained_delivery(self):
        s = demo(3)
        self.addCleanup(s.db.close)
        x = s.summary("P-001")["reading"]
        args = dict(
            volume_m3=x["flow_m3h"] * 1.8,
            head_m=x["head_m"] * 0.8,
            hours=3,
            limit_kw=x["kw"],
            tariffs=[9, 1, 2],
        )

        def solve(**kw):
            return s.call(
                "optimize", dict(asset="P-001", inputs={**args, **kw}), role="viewer"
            )

        plan = solve()
        self.assertEqual(plan["speed_pct"], 90)
        self.assertAlmostEqual(plan["duty_hours"][0], 0)
        self.assertAlmostEqual(plan["cost_inr"], plan["kw"] * 3)
        self.assertAlmostEqual(plan["delta_kwh"], -x["kw"] * 1.8 * 0.19)
        for p in (
            dict(limit_kw=0.01),
            dict(head_m=x["head_m"] + 1),
            dict(tariffs=[0]),
            dict(volume_m3=x["flow_m3h"] * 4),
        ):
            with self.assertRaises(ValueError):
                solve(**p)
