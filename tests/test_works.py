"""Expected physics, operator boundaries and hardware-free regression."""

import json
import math
import time
import unittest
from copy import deepcopy
from unittest.mock import patch

import numpy as np

from lab.fleet.store import Store, dump
from lab.neuro import graph
from lab.works import edge, inference, lifetime, motor, portfolio, report, station
from lab.works import examples as ex


class Studies(unittest.TestCase):
    def test_capacity_and_intervention(self):
        r = report.analyze(dict(origin="synthetic", station=ex.station()))
        s = r["station"]
        self.assertAlmostEqual(s["scale"][0], 1, places=2)
        self.assertAlmostEqual(s["scale"][1], 0.72, places=2)
        self.assertLess(s["proposed_mae_m3h"], s["nominal_mae_m3h"])
        self.assertGreater(s["validation_mae_m3h"], 5)
        self.assertGreaterEqual(s["candidate"]["flow"], 40)
        self.assertTrue(any(x["component"] == "Pump 2" for x in r["findings"]))
        f = s["forecast"]
        self.assertEqual(f["draws"], 2048)
        self.assertGreater(f["spill_fraction"], s["recovery"][1]["spill_fraction"])
        self.assertTrue(all(0 <= v <= 80 for row in f["hourly"] for v in row["wet"]))
        self.assertEqual(f, station.study(ex.station())["forecast"])

    def test_nonidentifiable_speeds_and_bad_levels(self):
        spec = ex.station()
        for row in spec["intervals"]:
            row.update(head_m=12, speed_pu=[1, 1])
        self.assertIsNone(station.study(spec)["forecast"])
        spec["intervals"][1]["end_s"] = 990
        with self.assertRaises(ValueError):
            station.study(spec)
        spec = ex.station()
        spec["intervals"][0]["wet_m3"] = 78
        with self.assertRaises(ValueError):
            station.study(spec)
        spec = ex.station()
        spec["intervals"][0]["command_pu"] = [1, 1]
        for r in spec["intervals"]:
            r["downstream_m3h"] -= 4
        result = station.study(spec)
        self.assertEqual(result["standby"][0], "Missed start")
        self.assertIn("Unaccounted flow", [r["signal"] for r in result["alerts"]])

    def test_conservation(self):
        spec = dict(
            ex.station()["weather"],
            initial_runoff_m3=2,
            area_m2=1000,
            runoff=1,
            carry=0,
            rain_mm=[5, 10, 10],
            base_m3h=1,
            rain_sigma=0,
            max_derating=0,
        )
        result = station.forecast(spec, 5, 12, 3)
        self.assertEqual(result["spill_m3"], [14, 14, 14])
        self.assertEqual([r["spill_fraction"] for r in result["hourly"]], [0, 1, 1])
        with self.assertRaises(ValueError):
            station.forecast(dict(spec, runoff=True), 5, 12, 3)

    def test_motor(self):
        s = ex.recorder()
        r = motor.record(s)
        self.assertEqual(
            {e["kind"] for e in r["events"]},
            {"Start current", "Sag", "Swell", "Interruption", "Voltage harmonics"},
        )
        self.assertAlmostEqual(r["peak_voltage_thd_pct"], 8, places=3)
        self.assertEqual(r["transitions"][0]["gap_ms"], 40)
        self.assertEqual(r["flux_peak_hz"], 50)
        self.assertAlmostEqual(r["bearing_rms_a"], 0.18 / math.sqrt(2), places=5)
        s["star"][9] = 1
        self.assertIn("Contact overlap", [e["kind"] for e in motor.record(s)["events"]])
        s["ic"].pop()
        with self.assertRaises(ValueError):
            motor.record(s)

    def test_thermal(self):
        spec = ex.motor()
        spec["load"] = [dict(seconds=1800, rpm=0, kw=0, shaft_eff=1, ambient_c=30)]
        r = motor.observer(dict(spec, reference_c=30))
        self.assertEqual(r["equivalent_hot_h"], 0.5)
        self.assertIsNone(r["history"][0]["shaft_nm"])
        self.assertAlmostEqual(r["ir_change_pct"], -34)
        self.assertEqual({a["component"] for a in r["alerts"]}, {"Cable", "Motor"})
        with self.assertRaises(ValueError):
            motor.observer(dict(spec, coast_rpm=[1, 1, 2, 3, 4]))

    def test_budget_and_vendor(self):
        spec = ex.portfolio()
        budget = portfolio.optimize(spec)
        self.assertEqual(
            {r["action"] for r in budget["plan"]}, {"repair", "replace", "defer"}
        )
        for a, b in zip(budget["spent"], spec["budgets_inr"], strict=True):
            self.assertLessEqual(a, b)
        self.assertEqual(
            portfolio.optimize(dict(spec, budgets_inr=[0, 0]))["difference_inr"], 0
        )
        with self.assertRaises(ValueError):
            portfolio.optimize(dict(spec, budgets_inr=[-1]))
        a, b = portfolio.vendors(ex.service())
        self.assertEqual((a["repairs"], a["assessed"], a["repeat_fraction"]), (2, 1, 1))
        self.assertEqual(b["repeat_fraction"], 0)

    def test_redundancy_and_censoring(self):
        spec = ex.life()
        p = lifetime.system(spec)
        self.assertLess(p["restricted_mean_h"], p["support_h"])
        spec["required"] = [["P-001"], ["P-002"], ["Supply"]]
        self.assertLess(
            lifetime.system(spec)["restricted_mean_h"], p["restricted_mean_h"]
        )
        for a in spec["components"]:
            for row in a["peers"]:
                row["failed"] = False
        self.assertIsNone(lifetime.system(spec)["median_h"])
        spec["required"].append(["Supply"])
        with self.assertRaises(ValueError):
            lifetime.system(spec)
        sample = {
            str(i) + "_" + str(j): i * 10 for i in range(1, 4) for j in range(1, 6)
        }
        self.assertEqual(lifetime.relative_interval(sample)["covered"], 3)
        sample["3_5"] = 200
        self.assertEqual(lifetime.relative_interval(sample)["factor"], 1)

    def test_clock_and_decoding(self):
        spec = ex.capture()
        result = edge.decode(spec)
        self.assertEqual(
            [a["value"] for a in result["values"].values()], [1460, 61, 500]
        )
        self.assertEqual(result["skew_ns"], 40)
        for issue in (
            dict(locked=False),
            dict(master="Other"),
            dict(good=1),
            dict(length=3),
            dict(offset_ns=501),
            dict(local_ns=0),
            dict(hex="abcd00"),
        ):
            bad = deepcopy(spec)
            bad["frames"][0].update(issue)
            with self.assertRaises(ValueError):
                edge.decode(bad)
        spec["frames"][0]["channels"].append(dict(tag="x", at=1, format="i16"))
        with self.assertRaises(ValueError):
            edge.decode(spec)

    def test_deadlines_and_dry_firmware(self):
        spec = ex.timing()
        r = edge.deadlines(spec)[0]
        self.assertEqual((r["misses"], r["max_jitter_us"]), (1, 2))
        spec["events"].reverse()
        with self.assertRaises(ValueError):
            edge.deadlines(spec)
        bench = edge.bench()
        self.assertTrue(bench["passed"])
        self.assertEqual(bench["target"], "Host")
        with patch(
            "lab.works.edge.replies", return_value=["B Host 2048 3333 0 24"] * 5
        ):
            with self.assertRaises(ValueError):
                edge.bench()

    def test_only_observed_prefix(self):
        frame = graph.batch([(3, 100, 90, 8, 55, 1)])[0]
        original = inference.read(frame)
        frame[16:] = np.nan
        np.testing.assert_array_equal(inference.read(frame), original)
        self.assertEqual(len(original), 8)
        with self.assertRaises(ValueError):
            inference.read(frame[:15])

    def test_sources_and_exports(self):
        self.assertEqual(len(report.demo_reports()), 4)
        self.assertTrue(json.loads(dump(report.analyze(ex.packet())))["findings"])
        for invalid in (
            {},
            dict(origin="import", secret=3),
            dict(origin="site", motor={}),
            dict(origin="import", motor={}),
        ):
            with self.assertRaises(ValueError):
                report.analyze(invalid)


class Workflow(unittest.TestCase):
    def setUp(self):
        self.s = Store()
        self.addCleanup(self.s.db.close)
        self.site = dict(
            template="Wastewater", prefix="T", site="West", line="L", commit=True
        )
        self.s.call("onboard", self.site)
        self.asset = "T-001"

    def test_template_and_contract(self):
        p = dict(self.site, prefix="X")
        with self.assertRaises(PermissionError):
            self.s.call("onboard", p, role="engineer")
        self.assertEqual(len(self.s.call("onboard", dict(p, commit=False))), 3)
        self.s.call(
            "agreement",
            dict(
                plan="Annual", assets=5, expires=int(time.time()) + 180, reference="A"
            ),
        )
        with self.assertRaises(ValueError):
            self.s.call("onboard", p)
        self.assertEqual(len(self.s.call("fleet")["assets"]), 3)
        self.s.call(
            "agreement",
            dict(plan="Pilot", assets=10, expires=int(time.time()) + 90, reference="B"),
        )
        self.s.call("onboard", p)
        with self.assertRaises(ValueError):
            self.s.call("onboard", p)
        self.assertEqual(len(self.s.call("fleet")["assets"]), 6)
        with self.assertRaises(PermissionError):
            self.s.call("agreement", {}, role="viewer")

    def test_site_study_never_creates_evidence(self):
        spec = dict(
            asset=self.asset,
            reference="Confidential",
            input=dict(origin="synthetic", station=ex.station()),
        )
        with self.assertRaises(ValueError):
            self.s.call("attach_study", spec)
        spec["input"]["origin"] = "import"
        with self.assertRaises(PermissionError):
            self.s.call("attach_study", spec, role="technician")
        self.s.call("attach_study", spec, role="engineer")
        with self.assertRaises(ValueError):
            self.s.call("attach_study", spec)
        result = self.s.call("engineering", dict(asset=self.asset), role="viewer")
        self.assertIn("Unverified", result["latest"]["result"]["source"])
        self.assertNotIn("Confidential", dump(result["dossier"]))
        self.assertNotIn(self.asset, dump(result["dossier"]))
        self.assertEqual(self.s.call("industry", dict(asset=self.asset))["records"], [])
        demo = Store(demo=True)
        self.addCleanup(demo.db.close)
        with self.assertRaises(PermissionError):
            demo.call("attach_study", spec)

    def test_claim(self):
        ref = dict(asset=self.asset, job=1)
        self.s.sql(
            "INSERT INTO jobs(asset,state,body) VALUES(?,'Closed',?)",
            (
                self.asset,
                dump(
                    dict(
                        fault_confirmed=True,
                        created=100,
                        completed=300,
                        cause="Vibration",
                    )
                ),
            ),
        )
        self.s.db.commit()
        with self.assertRaises(ValueError):
            self.s.call("claim", ref)
        proof = self.s.call(
            "proof",
            dict(
                asset=self.asset,
                kind="warranty",
                reference="source",
                summary="test",
                sha256="a" * 64,
                expires=int(time.time()) + 60,
            ),
            actor="operator",
        )
        self.s.call(
            "judge",
            dict(id=proof["id"], decision="Accepted", comment="Reviewed"),
            actor="peer",
        )
        self.assertIn("Draft", self.s.call("claim", ref)["ticket"]["status"])
        self.s.sql("UPDATE proofs SET expires=0")
        self.s.db.commit()
        with self.assertRaises(ValueError):
            self.s.call("claim", ref)

    def test_active_review_and_candidate(self):
        with self.assertRaises(ValueError):
            self.s.call("learn")
        frames = graph.batch(
            [
                (mask, 135 + j * 29, 50, 7 + j, 42 + j, 2)
                for mask in (0, 3)
                for j in range(3)
            ]
        )
        for i, frame in enumerate(frames):
            request = dict(
                asset="T-00" + str(i % 3 + 1),
                origin="import",
                reference="Capture",
                frame=frame[:16].tolist(),
            )
            q = self.s.call("incident", request, role="engineer")
            with self.assertRaises(ValueError):
                self.s.call("incident", request, role="engineer")
            self.s.call(
                "label",
                dict(id=q["id"], cause=graph.CAUSES[i // 3]),
                actor="a",
                role="technician",
            )
            decision = dict(id=q["id"], accept=True, reason="Instrument log")
            with self.assertRaises(PermissionError):
                self.s.call("decide_label", decision, actor="a", role="engineer")
            self.s.call("decide_label", decision, actor="b", role="engineer")
        a = self.s.call("learn", role="engineer")
        self.assertEqual((a["assets"], a["cases"]), (3, 6))
        self.assertEqual(
            self.s.call("engineering")["review"]["model"]["digest"], a["digest"]
        )
        self.assertFalse(self.s.many("SELECT * FROM models"))
        self.assertTrue(self.s.audit()["entries"])


class GatewayFlow(unittest.TestCase):
    def test_approved_profile_to_durable_queue(self):
        import sqlite3
        import tempfile
        from pathlib import Path
        from types import SimpleNamespace

        from lab.data import ROOT
        from lab.works.cli import run

        folder = ROOT / "examples/works"
        frames = json.loads((folder / "frames.json").read_text())
        with tempfile.TemporaryDirectory() as temp:
            base = Path(temp)
            a = SimpleNamespace(
                task="queue",
                config=folder / "profile.json",
                input=base / "raw.json",
                spool=base / "queue.sqlite",
            )
            a.input.write_text(dump(frames))
            with self.assertRaises(ValueError):
                run(a)
            self.assertFalse(a.spool.exists())
            frames["origin"] = "import"
            with patch("time.time", return_value=2), patch("builtins.print"):
                a.input.write_text(dump(frames))
                run(a)
                run(a)
                frames["frames"][0]["scale"] = 22
                a.input.write_text(dump(frames))
                with self.assertRaises(ValueError):
                    run(a)
            conn = sqlite3.connect(a.spool)
            try:
                rows = conn.execute("SELECT payload FROM spool").fetchall()
                self.assertEqual(len(rows), 1)
                point = json.loads(rows[0][0])["reading"]
                self.assertAlmostEqual(point["amps"], 9.6)
                self.assertAlmostEqual(point["kw"], 4.5)
                self.assertEqual(point["rpm"], 1460)
            finally:
                conn.close()

    def test_holdout_excluded_from_fitting(self):
        spec = ex.station()
        old = station.study(spec)
        spec["intervals"][-1]["inlet_m3h"] += 24
        result = station.study(spec)
        self.assertEqual(old["scale"], result["scale"])
        self.assertIsNone(result["forecast"])
        self.assertGreater(result["proposed_mae_m3h"], old["proposed_mae_m3h"])
