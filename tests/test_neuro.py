import importlib.util
import io
import json
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

import numpy as np

from lab import line
from lab.data import ROOT, simulate
from lab.neuro import graph
from lab.neuro.calibrate import identify
from lab.neuro.energy import dispatch, options
from lab.neuro.study import study


class Studies(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = study()

    def test_causal_forecast(self):
        r = self.r
        self.assertEqual((r["risk"]["nominal"], r["risk"]["last_clear"]), (688, 685))
        self.assertTrue(r["risk"]["low"] < 688 < r["risk"]["high"])
        self.assertEqual(r["risk"], study(duration=180)["risk"])
        for d in (205, 206):
            check = line.rows(16, 480, d)
            self.assertEqual(any(x["spill_m3"] for x in check), d == 206)
        clear = study(mask=0, inflow=7)
        self.assertIsNone(clear["risk"]["nominal"])
        self.assertIsNone(clear["risk"]["last_clear"])
        self.assertTrue(study(mask=1)["diagnosis"]["outside_training"])
        self.assertEqual(study(policy=1)["risk"]["last_clear"], 656)
        for p in (
            dict(start=0),
            dict(duration=1),
            dict(spread=-1),
            dict(policy=6),
            dict(dc="other"),
            dict(mask=True),
            dict(inflow=float("nan")),
        ):
            with self.assertRaises(ValueError):
                study(**p)
        json.dumps(r, allow_nan=False)

    def test_comparison(self):
        plans = self.r["strategies"]
        self.assertEqual(len(plans), 5)
        for i, p in enumerate(plans):
            if i < 3:
                raw = line.summary(line.rows(16, 480, 300, 9.4, i))
                self.assertEqual(p["cost"], raw["cost_inr"])
                self.assertEqual(p["starts"], raw["starts"])
            self.assertEqual(sum(p["peak_blocks"]), 32)
            if p["eligible"]:
                self.assertLessEqual(p["spill"], plans[0]["spill"])
        self.assertFalse(plans[3]["eligible"])
        self.assertGreater(len(set(graph.weights()["policy"])), 1)
        self.assertLess(plans[-1]["spill"], plans[0]["spill"])

    def test_microgrid(self):
        for pv, k in [(0, 0), (60, 16), (5, 0), (3, 8)]:
            energy = dispatch(line.rows(), pv, k)
            self.assertLess(abs(energy["balance_error"]), 1e-7)
            self.assertTrue(all(k * 0.1 <= t[4] <= k * 0.9 for t in energy["trace"]))
            self.assertTrue(all(t[5] * t[6] == 0 for t in energy["trace"]))
            if not pv and not k:
                self.assertAlmostEqual(energy["cost"], energy["baseline"])
        for params in [dict(discount=0), dict(discount=0.07, years=10)]:
            o = options(10000, **params)
            self.assertEqual(len(o), 3)
            self.assertEqual(o, sorted(o, key=lambda p: p["present_cost"]))
        with self.assertRaises(ValueError):
            options(30, years=0)

    def test_motor(self):
        nominal = identify(simulate("healthy"))["latest"]
        for kind, key in [("drag", "friction"), ("winding", "ohm")]:
            est = identify(simulate(kind))["latest"]
            for prefix in ("network_", ""):
                self.assertGreater(est[prefix + key], 1.45 * nominal[prefix + key])
        packet = simulate("healthy")
        packet["valid"][:] = 0
        with self.assertRaises(ValueError):
            identify(packet)

    def test_no_lookahead(self):
        rows = graph.batch([(16, 480, 300, 9.4, 0, 0)])[0]
        a = graph.diagnose(rows)
        self.assertEqual(a["hypotheses"][0]["cause"], "Conveyor jam")
        rows[16:, :] = np.nan
        self.assertEqual(a, graph.diagnose(rows))
        with self.assertRaises(ValueError):
            graph.features(rows[:12])
        self.assertIn("CAN_BLOCK", graph.cypher())

    @unittest.skipUnless(
        importlib.util.find_spec("onnxruntime"), "Requires ONNX Runtime"
    )
    def test_onnx(self):
        self.assertEqual(os.environ["ORT_DISABLE_TELEMETRY"], "1")
        import onnxruntime as ort

        ort.disable_telemetry_events()
        sess = ort.InferenceSession(
            str(ROOT / "research/graph.onnx"), providers=["CPUExecutionProvider"]
        )
        z = np.array(
            [
                graph.features(t)
                for t in graph.batch([(m, 450, 200, 10.0, 23, 0) for m in graph.MASKS])
            ],
            dtype="float32",
        )
        logits, out = sess.run(None, {"features": z})
        for x, a, f in zip(z, logits, out):
            p, b = graph.infer(x)
            np.testing.assert_allclose(
                np.exp(a - a.max()) / np.exp(a - a.max()).sum(), p, atol=1e-5
            )
            np.testing.assert_allclose(1 / (1 + np.exp(-f)), b, atol=1e-5)

    @unittest.skipUnless(
        importlib.util.find_spec("torch"), "Requires research environment"
    )
    def test_federation(self):
        from research.neuro import aggregate, local, samples

        w = graph.weights()["graph"]
        one = local(w, "west", samples(123, 8), 1)
        two = local(w, "east", samples(83, 16), 1)
        self.assertEqual(set(one), {"parent", "weights", "site", "count"})
        avg = aggregate(w, [one, two])
        key = "root.bias"
        np.testing.assert_allclose(
            avg[key],
            (np.array(one["weights"][key]) + 2 * np.array(two["weights"][key])) / 3,
            atol=1e-6,
        )
        for updates in [
            [one, one],
            [one, dict(two, parent="expired")],
            [one, dict(two, count=-1)],
        ]:
            with self.assertRaises(ValueError):
                aggregate(w, updates)

    def test_capture(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "jam.csv"
            trace = subprocess.check_output(
                [line.BINARY, "16", "480", "300", "9.4", "0", "0"], text=True
            )
            path.write_text(trace)
            result = graph.inspect_csv(path, 480)
            self.assertEqual(result["hypotheses"][0]["cause"], "Conveyor jam")
            self.assertEqual(
                result["hypotheses"],
                graph.inspect_csv(path, 480, candidate=graph.MODEL)["hypotheses"],
            )
            if importlib.util.find_spec("onnxruntime"):
                result2 = graph.inspect_csv(path, 480, onnx=True)
                self.assertEqual(
                    result["hypotheses"][0]["cause"], result2["hypotheses"][0]["cause"]
                )
            path.write_text(trace.replace("\n481,", "\n489,"))
            with self.assertRaisesRegex(ValueError, "Non-contiguous"):
                graph.inspect_csv(path, 480)

    def test_plant_export_round_trip(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "jam.csv"
            args = SimpleNamespace(
                trace=path, mask=16, start=480, duration=300, inflow=9.4,
                devices=None, campaign=False, receipt=None,
            )
            with redirect_stdout(io.StringIO()):
                line.run(args)
            self.assertEqual(
                graph.inspect_csv(path, 480)["hypotheses"][0]["cause"], "Conveyor jam"
            )
            original = path.read_text()
            for bad in ("480.5", "nan", "inf"):
                path.write_text(original.replace("\n480.0,", f"\n{bad},"))
                with self.assertRaisesRegex(ValueError, "whole minute"):
                    graph.inspect_csv(path, 480)

    def test_durations(self):
        from lab.neuro.study import sweep

        result = sweep()
        self.assertEqual(result["runs"], 6480)
        self.assertEqual(
            [d["shortest_spill_min"] for d in result["results"][::3]],
            [240, 213, 206, 201, 172, 166],
        )
        self.assertEqual(
            result, json.loads((ROOT / "reports/neuro-sweep.json").read_text())
        )
