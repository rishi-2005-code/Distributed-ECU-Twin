"""All captures, gateways, evidence and order receipts in this suite are fixtures."""

import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
import wave
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import numpy as np

from lab import bench, line
from lab.__main__ import main
from lab.fleet import analysis, edge
from lab.fleet.demo import demo
from lab.fleet.store import Store, dump, sha
from lab.pilot import acceptance, condition, gateway, onset, orders, sensing, tenants
from lab.plant_review import CHANNELS


class Pilot(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.dir = Path(folder.name)
        self.path = self.dir / "site.sqlite"
        self.s = Store(self.path)
        self.addCleanup(self.s.db.close)
        self.t = int(time.time()) - 1
        self.a = dict(
            id="P1",
            name="Fixture",
            kind="pump",
            family="P",
            serial="TEST",
            site="Plant",
            expected_seconds=60,
        )
        self.s.call("register", self.a)
        self.p = dict(asset="P1")
        self.x = dict(
            seconds=60,
            kw=4,
            rpm=1470,
            temp_c=43,
            amps=7,
            vibration_mg=10,
            load_pct=60,
            head_m=13,
            flow_m3h=9,
        )
        self.spec = dict(
            **self.p,
            serial="TEST",
            warranty_until="2030-01-01",
            manufacturer="Test",
            model="A",
            datasheet="Fig 2",
            rated_amps=12,
            rated_rpm=1470,
            rated_volts=415,
            rated_kw=4,
            curve=[[0, 18], [18, 10]],
        )

    def cli(self, *args):
        with (
            patch.object(
                sys, "argv", ["lab", "pilot", "--db", str(self.path), *map(str, args)]
            ),
            redirect_stdout(io.StringIO()) as f,
        ):
            main()
            return json.loads(f.getvalue())

    def proof(self, kind, **params):
        return self.s.call(
            "proof",
            dict(
                **self.p,
                kind=kind,
                sha256=sha([kind, params]),
                reference="Section 1",
                summary="Coupling clearance at point XQ7",
                **params,
            ),
            "tech",
            "engineer",
        )

    def accept(self, row):
        self.s.call(
            "judge",
            dict(id=row["id"], decision="Accepted", comment="Unit test"),
            "second",
        )

    def industry(self):
        return self.s.call("industry", self.p, "user", "viewer")

    def test_empty_site_and_nameplate(self):
        self.assertEqual(self.industry()["screening"]["state"], "Withheld")
        self.assertTrue(all(t["value"] is None for t in self.industry()["targets"]))
        spec = self.s.call("nameplate", self.spec)
        self.assertEqual(condition.twin(spec, self.x)["deviation_m"], -1)
        self.assertEqual(
            condition.twin(spec, dict(self.x, rpm=10))["status"], "Outside curve"
        )
        self.assertEqual(
            condition.twin(spec, dict(self.x, kw=0.01))["status"],
            "Check sensors and units",
        )
        self.assertIsNone(condition.twin(spec, dict(self.x, flags=1)))
        for bad in [
            dict(serial="other"),
            dict(rated_kw=10000),
            dict(warranty_until="bad"),
            dict(curve=[[2, 0], [1, 2]]),
        ]:
            with self.assertRaises(ValueError):
                self.s.call("nameplate", dict(self.spec, **bad))
        self.assertEqual(
            condition.waste(dict(reading=dict(self.x, flags=0, pf=0.7), stale=False)),
            ["Low power factor"],
        )

    def test_proof_alteration_and_tenant_restore(self):
        from lab.fleet.security import backup, restore

        row = self.proof("scope")
        self.accept(row)
        with self.s.db:
            self.s.sql("UPDATE proofs SET reviewer='tampered'")
        with self.assertRaisesRegex(ValueError, "journal"):
            self.industry()
        with patch.dict(os.environ, NT_TENANT="north"):
            north = Store()
            self.addCleanup(north.db.close)
            backup(north, self.dir / "copy", "test-fixture-passphrase-only")
        with patch.dict(os.environ, NT_TENANT="west"):
            with self.assertRaisesRegex(ValueError, "different tenant"):
                restore(
                    self.dir / "copy",
                    self.dir / "copy.sqlite",
                    "test-fixture-passphrase-only",
                )
            self.assertFalse((self.dir / "copy.sqlite").exists())

    def test_reviews_and_journal(self):
        row = self.proof("scope")
        decision = dict(id=row["id"], decision="Accepted", comment="Review")
        for who, role in [("tech", "admin"), ("reviewer", "engineer")]:
            with self.assertRaises(PermissionError):
                self.s.call("judge", decision, who, role)
        self.accept(row)
        self.assertEqual(
            self.industry()["checks"]["Commercial"][0]["status"], "Accepted"
        )
        with self.assertRaises(ValueError):
            self.accept(row)
        for kind in ["forged", "instrument", "hil", "warranty", "offline", "pilot"]:
            with self.assertRaises(ValueError):
                self.proof(kind)
        self.accept(self.proof("diagram"))
        refs = self.s.call(
            "ask", dict(**self.p, question="What is the coupling clearance at XQ7?")
        )["references"]
        self.assertTrue(any("Drawing" in x["title"] for x in refs))
        self.accept(self.proof("calibration", expires=self.t + 200))
        with patch("time.time", return_value=self.t + 300):
            self.assertEqual(self.industry()["records"][0]["status"], "Expired")
        out = self.dir / "review.json"
        info = self.cli("dossier", "--asset", "P1", "--out", out)
        packet = json.loads(out.read_text())["packet"]
        self.assertEqual(info["sha256"], sha(packet))
        self.assertEqual(packet["journal_head"], self.s.audit()["head"])
        self.s.db.execute("UPDATE journal SET actor='tampered' WHERE id=1")
        self.s.db.commit()
        with self.assertRaises(ValueError):
            acceptance.dossier(self.s, "P1", self.dir / "other.json")

    def test_value_includes_losses_and_blocks_double_counting(self):
        params = dict(days=1, cost=10, tariff=5, intervention=self.t - 86400)
        with self.assertRaisesRegex(ValueError, "80%"):
            self.proof("savings", **params)
        for i in range(2):
            with self.s.db:
                self.s.add(
                    "P1",
                    params["intervention"] + i * 86400,
                    dict(self.x, seconds=86400, kw=4 + i),
                    "test",
                )
        result = self.s.call("comparison", dict(self.p, **params))
        self.assertEqual(result["net_inr"], -130)
        self.assertIsNone(result["payback_months"])
        row = self.proof("savings", **params)
        self.assertIsNone(self.industry()["billing"]["net_inr"])
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            self.proof("savings", **dict(params, cost=11))
        self.accept(row)
        self.assertEqual(self.industry()["billing"]["net_inr"], -130)
        self.assertEqual(self.industry()["targets"][-2]["status"], "Below target")

    def test_pilot_without_reviewed_alarms(self):
        for i in range(2, 6):
            self.s.call("register", dict(self.a, id="P" + str(i)))
        with self.assertRaisesRegex(ValueError, "90 complete"):
            self.proof("pilot", days=90, missed=0, downtime_min=10)
        with patch("lab.pilot.field.window", return_value=dict(ready=True, end=self.t)):
            self.accept(self.proof("pilot", days=90, missed=0, downtime_min=10))
        r = self.industry()
        self.assertEqual(r["targets"][1]["status"], "Met")
        self.assertEqual(r["targets"][2]["status"], "Unavailable")
        self.assertEqual(r["targets"][0]["status"], "Below target")
        with patch("time.time", return_value=self.t + 32 * 86400):
            self.assertEqual(self.industry()["targets"][1]["status"], "Unavailable")

    def test_qualification_gate(self):
        fixture = subprocess.check_output(
            ["build/recorder_test", "fixture"]
        ).splitlines(keepends=True)
        fake = self.dir / "serial-fixture"
        bench.record(
            fake,
            dict(
                origin="synthetic", asset="P1", mode="rotation", seconds=3, hours=None
            ),
            fixture,
        )
        with self.assertRaisesRegex(ValueError, "Synthetic"):
            acceptance.qualify(self.s, [fake], None, None, None)
        src = self.dir / "spec.json"
        ref = self.dir / "reference.csv"
        receipt = self.dir / "receipt.json"
        cfg = dict(
            serial="TEST",
            valid_from=self.t - 5,
            expires=self.t + 500,
            limit=dict.fromkeys(CHANNELS, 1),
            uncertainty=dict.fromkeys(CHANNELS, 0.1),
        )
        src.write_text(dump(cfg))
        ref.write_text("mock")
        receipt.write_text("mock")
        session = dict(
            captured_utc=datetime.now(timezone.utc).isoformat(),
            mode="idle",
            measured_minus_reference=dict.fromkeys(CHANNELS, 0.3),
        )
        report = dict(
            asset="P1",
            missing=[],
            serial_replay=dict(nodes=4, replies=5760, sha256=sha("mock")),
            bench=[session, dict(session, mode="rotation")],
        )
        with patch.object(acceptance, "review", return_value=report):
            args = (self.s, [], receipt, ref, src)
            session["measured_minus_reference"]["temp_c"] = 0.95
            with self.assertRaisesRegex(ValueError, "Outside"):
                acceptance.qualify(*args)
            self.assertFalse(self.industry()["records"])
            session["measured_minus_reference"]["temp_c"] = 0.1
            result = acceptance.qualify(*args)
            self.assertEqual(result["instrument"]["status"], "Pending")
            self.assertEqual(
                self.industry()["checks"]["Physical hardware"][1]["status"], "Pending"
            )

    def test_mask_transfer_and_abstention(self):
        self.s.call("register", dict(self.a, id="P2"))
        band = analysis.mode(self.x)
        for key in ("P1", "P2"):
            with self.s.db:
                for i in range(6):
                    self.s.add(
                        key, self.t - (18 - i) * 60, dict(self.x, rpm=1470 + i), "test"
                    )
                version = self.s.one("SELECT id FROM models WHERE asset=?", (key,))[
                    "id"
                ]
                self.s.confirm(key, version)
        original = self.s.model("P1", band)
        trial = self.s.call("transfer", dict(**self.p, peer="P2", band=band))
        self.assertEqual(trial["model"]["donor"]["asset"], "P2")
        self.assertEqual(original, self.s.model("P1", band))
        with self.assertRaises(ValueError):
            self.s.call("transfer", dict(**self.p, peer="P1", band=band))
        with self.s.db:
            for i in range(12):
                self.s.add(
                    "P1", self.t - (11 - i) * 60, dict(self.x, vibration_mg=30), "test"
                )
        c = self.industry()["screening"]
        self.assertTrue(c["drift_assessed"])
        self.assertIn("vibration_mg", c["drift"])
        self.assertEqual(c["state"], "Unclassified")
        self.assertIsNone(c["cause"])
        self.assertIsNotNone(c["onset"])
        a = self.s.summary("P1", True)
        a["evidence"] = [
            dict(t=self.t, kind=k, metrics=dict(review=True))
            for k in ("sound", "thermal", "visual", "current", "vibration")
        ]
        c = condition.diagnose(a, original)
        self.assertEqual(sum(c["modalities"].values()), 5)
        a["stale"] = True
        self.assertEqual(condition.diagnose(a, original)["state"], "Withheld")

    def test_examples_are_reproducible_and_demo_only(self):
        from tools.pilot_examples import generate

        examples = generate()
        self.assertEqual(
            examples, json.loads(Path("reports/pilot-examples.json").read_text())
        )
        self.assertEqual(examples["commercial"]["reduction"]["net_inr"], 74.4)
        self.assertEqual(examples["commercial"]["increase"]["net_inr"], -314.4)
        self.assertIsNone(self.industry()["examples"])

    def test_demo_cannot_claim_evidence(self):
        s = demo(1)
        self.addCleanup(s.db.close)
        r = s.call("industry", dict(asset="P-001"))
        self.assertIsNone(r["metrics"]["availability"])
        with self.assertRaises(PermissionError):
            s.call("proof", dict(asset="P-001"))

    def test_automatic_onset_and_cascade(self):
        def write(mask):
            p = self.dir / f"{mask}.csv"
            p.write_bytes(
                subprocess.check_output(
                    [line.BINARY, str(mask), "480", "300", "9.4", "0", "0"]
                )
            )
            return p

        base, path = write(0), write(16)
        event = onset.detect(path, base)
        self.assertEqual((event["onset"], event["detected_at"]), (480, 482))
        self.assertIsNone(onset.detect(base, base)["onset"])
        path.write_text(path.read_text().replace("\n2,", "\n3,"))
        with self.assertRaises(ValueError):
            onset.detect(path, base)
        prediction = onset.cascade([[19.9, 8, 4, 10, 0, 0, 0, 0, 1, 3]] * 8)
        self.assertEqual(prediction["minutes_to_event"]["Overflow"], 1)

    def test_waveforms(self):
        def wav(path, peak):
            times = np.arange(24000) / 24000
            x = (
                peak
                * np.cos(2 * np.pi * 3000 * times)
                * (1 + 0.3 * np.sin(2 * np.pi * 50 * times))
            )
            with wave.open(str(path), "wb") as f:
                f.setparams((1, 2, 24000, 0, "NONE", ""))
                f.writeframes(x.astype("<i2").tobytes())

        a, b = self.dir / "test.wav", self.dir / "ref.wav"
        wav(a, 4000)
        wav(b, 1000)
        r = self.cli(
            "vibration",
            a,
            "--reference",
            b,
            "--scale",
            0.01,
            "--asset",
            "P1",
            "--end",
            self.t,
        )
        self.assertTrue(r["review"])
        self.assertEqual((r["peak_hz"], r["envelope_hz"]), (3000, 50))
        with self.assertRaises(ValueError):
            sensing.vibration(a, a, 0.01)
        wav(a, 0)
        with self.assertRaises(ValueError):
            sensing.spectrum(a, 0.01)

    def test_whole_machine_intervals(self):
        csvfile = self.dir / "audit.csv"
        with csvfile.open("w") as f:
            out = csv.writer(f)
            out.writerow("asset family partition hours forecast_h failure_h".split())
            for i in range(11):
                for age in (2, 4):
                    out.writerow(
                        [
                            f"M{i}",
                            "A",
                            "calibration" if i < 9 else "test",
                            age,
                            100 - age + (i if i != 9 else 2),
                            100,
                        ]
                    )
        r = self.cli("life", csvfile)["cohorts"][0]
        self.assertEqual((r["radius_h"], r["covered"], r["test"]), (8, 1, 2))
        with csvfile.open("a") as f:
            f.write("M0,A,test,9,91,100\n")
        with self.assertRaises(ValueError):
            sensing.calibrate(csvfile)

    def test_gateway_retries_and_quality(self):
        cfg = json.loads(Path("examples/pilot/gateway.json").read_text())
        snapshot = {
            v["node"]: dict(
                t=self.t, quality="Good", value=self.x[k] / v.get("factor", 1)
            )
            for k, v in cfg["tags"].items()
        }
        path = self.dir / "queue.sqlite"
        src = self.dir / "snapshot.json"
        src.write_text(dump(snapshot))
        self.assertTrue(
            self.cli(
                "gateway",
                "examples/pilot/gateway.json",
                "--snapshot",
                src,
                "--queue",
                path,
            )["added"]
        )
        self.assertFalse(gateway.queue(cfg, snapshot, path)["added"])
        rpm = snapshot[cfg["tags"]["rpm"]["node"]]
        rpm["value"] = 40
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            gateway.queue(cfg, snapshot, path)
        rpm["quality"] = "Bad"
        with self.assertRaises(ValueError):
            gateway.queue(cfg, snapshot, path)
        rpm.update(quality="Good", t=self.t - 5)
        with self.assertRaisesRegex(ValueError, "skewed"):
            gateway.queue(cfg, snapshot, path)
        q = edge.Spool(path)
        self.addCleanup(q.db.close)
        self.assertEqual(
            json.loads(q.db.execute("SELECT payload FROM spool").fetchone()[0])[
                "reading"
            ]["kw"],
            4,
        )

    def test_tenant_isolation(self):
        sites = json.loads(Path("examples/pilot/tenants.json").read_text())
        rendered = self.cli(
            "tenants", "examples/pilot/tenants.json", "--out", self.dir / "units"
        )
        self.assertEqual(len(rendered["units"]), 2)
        with self.assertRaises(ValueError):
            tenants.render(sites + sites, self.dir / "same")
        sites[0]["brand"] = "a\nExecStart=x"
        with self.assertRaises(ValueError):
            tenants.render(sites, self.dir / "bad")
        db = self.dir / "only-north"
        with patch.dict(os.environ, NT_TENANT="north"):
            Store(db).db.close()
            with self.assertRaises(ValueError):
                Store(self.path)
        with patch.dict(os.environ, NT_TENANT="west"):
            with self.assertRaises(ValueError):
                Store(db)
        with self.assertRaises(ValueError):
            Store(db)

    def test_erp_receipt(self):
        s = self.s
        with s.db:
            s.sql(
                "INSERT INTO jobs VALUES(1,'P1','Scheduled',?)",
                (dump(dict(asset="P1", cause="test")),),
            )
            s.sql(
                "INSERT INTO outgoing VALUES(1,1,'maximo',?,'Queued',NULL)",
                (dump(dict(asset="P1", key="test", payload={"description": "test"})),),
            )
        cfg = json.loads(Path("examples/pilot/erp.json").read_text())
        data = dict(reference="W123", updated=self.t, status="Completed")
        calls = []

        class Connection:
            status = 200

            def __init__(self, *args, **kw):
                pass

            def request(self, method, path, body, headers):
                calls.append((method, path))
                self.path = path

            def getresponse(self):
                return self

            def getheader(self, key):
                return None

            def read(self, n):
                if "token" in self.path:
                    return b'{"access_token":"fixture","token_type":"Bearer"}'
                if "status" in self.path:
                    return dump(data).encode()
                return b'{"wonum":"W123"}'

            def close(self):
                pass

        with patch.dict(os.environ, NT_CLIENT_ID="test", NT_CLIENT_SECRET="test"):
            self.assertEqual(
                orders.exchange(s, cfg, 1, True, Connection)["reference"], "W123"
            )
            self.assertEqual(
                orders.exchange(s, cfg, 1, False, Connection)["status"], "Completed"
            )
        self.assertTrue(orders.receive(s, 1, data)["duplicate"])
        for invalid in [
            dict(data, reference="W2"),
            dict(data, updated=self.t - 1),
            dict(data, status="Open"),
        ]:
            with self.assertRaises(ValueError):
                orders.receive(s, 1, invalid)
        self.assertEqual(
            s.one("SELECT state FROM jobs WHERE id=1")["state"], "Scheduled"
        )
        self.assertEqual(self.proof("erp", item=1)["status"], "Pending")
        self.assertNotIn("test", s.one("SELECT digest FROM remote_jobs")["digest"])
