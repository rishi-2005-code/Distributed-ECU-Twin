import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

from lab.fleet.analysis import energy, pool, quality, reading, survival, waveform
from lab.fleet.demo import demo
from lab.fleet.services import PROVIDERS, dispatch_order
from lab.fleet.store import Store, dump
from lab.rotating import burst


class Fleet(unittest.TestCase):
    def setUp(self):
        self.s = demo(6)
        self.addCleanup(self.s.db.close)
        self.k = {"asset": "P-001", "job": 1}

    def change(self, op, **data):
        return self.s.call(op, {**self.k, **data})

    def approve(self):
        self.change("inspect", text="Checked", confirmed=True)
        return self.change("approve", tech="maya")

    def test_metrics(self):
        s = self.s
        d = self.change("passport")
        self.assertGreater(d["energy"]["kwh"], 0)
        self.assertGreater(d["energy"]["excess_inr"], 0)
        self.assertLess(d["risk"]["24"], d["risk"]["2160"])
        self.assertIn("Bearing", d["condition"]["causes"][0]["label"])
        self.assertTrue(
            self.change("scenario", inputs={"speed_pct": 90})["change_inr"] < 0
        )
        self.assertGreater(s.call("fleet")["counts"]["Normal"], 0)
        with self.assertRaises(ValueError):
            self.change("scenario", inputs=dict(load_pct=500))
        with self.assertRaises(ValueError):
            self.change("register", id="P-001", name="a", site="Site", family="f")
        with self.assertRaises(ValueError):
            reading({})
        self.assertIsNone(survival([(2, True)], 1)["24"])
        self.assertAlmostEqual(
            survival([(30, False)] * 10 + [(20, True)] * 10, 0)["24"], 0.5
        )
        self.assertIsNone(survival([(30, False)] * 10 + [(20, True)] * 10, 0)["720"])
        self.assertEqual(
            energy([dict(flags=0, kw=1, rpm=0, seconds=3600)], {})["idle_kwh"], 1
        )
        self.assertTrue(quality(dict(flags=0, kw=1, amps=0), []))
        self.assertTrue(
            quality(dict(flags=0, kw=1, amps=1, rpm=100, vibration_mg=0), [])
        )

    def test_workflow(self):
        s = self.s
        with self.assertRaises(PermissionError):
            s.call("approve", self.k, "v", "viewer")
        with self.assertRaises(ValueError):
            self.change("approve", tech="maya")
        s.call("schedule", {"site": "North", "hour": 3})
        self.assertEqual(self.approve()["status"], "Scheduled")
        self.assertEqual(
            self.change("plan", tech="maya")["scheduled"],
            self.s.jobs()[-1]["scheduled"] + 86400,
        )
        with self.assertRaises(ValueError):
            self.change("approve", tech="maya")
        self.change("repair", text="Repaired", cost=450)
        with self.assertRaises(ValueError):
            self.change("verify")
        self.change("recover")
        self.assertTrue(self.change("verify")["verification"]["passed"])
        self.assertEqual(self.s.jobs()[-1]["status"], "Closed")
        self.assertTrue(s.call("audit")["head"])
        with s.db:
            s.sql("UPDATE journal SET action='tampered' WHERE id=1")
        with self.assertRaises(ValueError):
            s.call("audit")

    def test_stock_and_pilot(self):
        self.k = dict(asset="M-005", job=3)
        self.assertEqual(self.approve()["status"], "Awaiting parts")
        self.assertTrue(any(p["waiting"] for p in self.s.call("inventory")))
        self.s.call(
            "restock", dict(site="North", sku="SENSOR", qty=1, lead=14, reserve=1)
        )
        self.assertEqual(self.change("reserve")["status"], "Scheduled")
        self.k = dict(asset="M-002", job=2)
        self.change("inspect", confirmed=False, text="No fault")
        self.change("dismiss", text="checked")
        report = self.s.call(
            "pilot",
            dict(days=1, missed=1, verified_benefit_inr=200, total_cost_inr=100),
        )
        self.assertEqual(report["recall"], 0.5)
        self.assertEqual(report["roi_pct"], 100)

    def test_enterprise(self):
        with self.assertRaises(ValueError):
            self.change("enqueue", provider="sap")
        self.approve()
        for name in PROVIDERS:
            self.assertTrue(self.change("enqueue", provider=name)["payload"])
        self.assertEqual(len(self.s.call("queue")), 5)
        with self.assertRaises(ValueError):
            self.change("enqueue", provider="maximo")
        receiver = Mock()
        conn = receiver.return_value
        response = conn.getresponse.return_value
        response.status = 201
        response.getheader.return_value = None
        response.read.return_value = b'{"wonum":"W-10"}'

        def deliver(i):
            return dispatch_order(
                self.s, i, "https://example.invalid/order", {}, {}, "operator", receiver
            )

        with self.assertRaises(ValueError):
            deliver(1)
        with patch.object(self.s, "demo", False):
            self.assertEqual(deliver(1)["reference"], "W-10")
            with self.assertRaises(ValueError):
                deliver(1)
            response.status = 500
            with self.assertRaises(RuntimeError):
                deliver(2)
            with self.assertRaises(ValueError):
                deliver(2)
            self.assertEqual(
                self.s.call("reconcile", dict(id=2, reference="CONFIRMED_ABSENT"))[
                    "state"
                ],
                "Queued",
            )

    def test_model_review(self):
        s = self.s
        a = self.change("export", version=1)
        b = s.call("export", dict(asset="P-004", version=4))
        with self.assertRaises(ValueError):
            pool([a, a])
        model = self.change("pool", sites=[a, b])
        self.assertEqual(model["model"]["n"], 16)
        self.change("confirm", version=model["id"])
        self.change("confirm", version=1)
        self.assertEqual(self.change("propose")["model"]["n"], 9)
        with self.assertRaises(ValueError):
            self.change("confirm", version=1)
        with self.assertRaises(ValueError):
            self.change(
                "cohort", histories=[dict(id="m", family="x", hours=10, failed=1)]
            )
        self.change(
            "cohort", histories=[dict(id="x", family="x", hours=10, failed=False)]
        )
        self.change("manual", id="D100", text="Quartz inspection plan.", title="Bench")
        self.assertIn("Quartz", dump(self.change("ask", question="Quartz")))
        for q in ("energy", "which five", "bearing", "P-001 status"):
            self.assertTrue(self.change("ask", question=q)["answer"])

    def test_site_mode(self):
        s = Store()
        self.addCleanup(s.db.close)
        s.call("register", dict(id="A", name="One", site="South", family="P4"))
        self.assertFalse(s.call("devices"))
        self.assertEqual(s.call("fleet")["counts"]["Offline"], 1)
        p = dict(
            asset="A",
            t=1000,
            reading=dict(
                rpm=1000, kw=1, amps=2, temp_c=36, vibration_mg=1, seconds=10, hours=100
            ),
        )
        s.call("ingest", p)
        self.assertTrue(s.call("passport", p)["stale"])
        with self.assertRaises(ValueError):
            s.call("ingest", p)
        with self.assertRaises(ValueError):
            s.call("scenario", p)
        with self.assertRaises(ValueError):
            s.call("recover", p)
        with self.assertRaises(ValueError):
            s.call("ingest", dict(p, t=1011, reading=dict(p["reading"], hours=10)))

    def test_burst(self):
        w = burst("rotor")
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "signal.csv"
            np.savetxt(
                p,
                np.column_stack(list(w.values())),
                delimiter=",",
                comments="",
                header=",".join(w),
            )
            z = waveform(p)
            self.assertLess(z["thd_pct"], 1)
            self.assertGreater(z["sideband_dbc"], -25)
