import os
import time
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from lab.fleet import edge
from lab.fleet.store import Store, dump, sha
from lab.pilot import field, ledger
from lab.water import twin, witness


class Site(unittest.TestCase):
    def setUp(self):
        self.s = Store()
        self.addCleanup(self.s.db.close)
        self.t = int(time.time())
        self.x = {"asset": "Pump"}
        self.s.call(
            "register",
            dict(
                id="Pump",
                site="Mill",
                family="Pump",
                name="P",
                expected_seconds=86400,
                criticality=5,
                repair_inr=500,
                outage_h=1,
                line="A",
            ),
        )

    def test_access(self):
        secret = edge.pair(self.s, "rec", "Pump", 1)
        x = dict(self.x, device="rec", floor=1, expires=self.t + 900)
        c = self.s.call
        with self.assertRaises(PermissionError):
            c("device_policy", x, "user", "engineer")
        self.assertEqual(c("device_policy", x)["state"], "Renew soon")
        with self.assertRaises(ValueError):
            c("device_policy", dict(x, floor=0))
        c("quarantine", dict(x, reason="Investigate"), "Ann", "engineer")
        body = dump(dict(t=self.t, version=1, fetch=2)).encode()
        with self.assertRaises(PermissionError):
            edge.receive(self.s, "rec", edge.mac(secret, body), body)
        with self.assertRaises(PermissionError):
            c("clear_device", dict(x, reason="Resolved"), "Ann")
        self.assertEqual(
            c("clear_device", dict(x, reason="Re-enrolled"), "Lee")["state"],
            "Renew soon",
        )
        with patch("time.time", return_value=self.t + 901):
            self.assertEqual(c("water", self.x)["devices"][0]["state"], "Expired")
            with self.assertRaises(PermissionError):
                edge.receive(self.s, "rec", edge.mac(secret, body), body)
        self.assertNotIn(secret, dump(c("water", self.x)))

    def test_study(self):
        c = self.s.call
        p = dict(
            self.x,
            input=dict(origin="synthetic", pump_twin=twin.packet()),
            reference="r",
        )
        with self.assertRaises(ValueError):
            c("attach_study", p)
        p["input"]["origin"] = "import"
        c("attach_study", p)
        d = c("water", self.x)
        self.assertFalse(d["exercises"])
        self.assertEqual(d["latest"]["result"]["diagnosis"]["state"], "Inspect")
        self.assertEqual(d["trial"]["complete"], 0)

    def test_signoff(self):
        key = Ed25519PrivateKey.generate()
        c = self.s.call
        with patch("time.time", return_value=self.t - 90 * 86400):
            c(
                "enroll_evaluator",
                dict(
                    self.x,
                    organisation="Evaluator",
                    public=key.public_key().public_bytes_raw().hex(),
                ),
            )
            for kind in field.REQUIRED:
                with self.s.db:
                    r = ledger.insert(self.s, "Pump", kind, "test", {}, sha(kind))
                c(
                    "judge",
                    dict(id=r["id"], decision="Accepted", comment="fixture"),
                    "reviewer",
                )
        with self.s.db:
            for day in range(90):
                self.s.sql(
                    "INSERT INTO samples VALUES(?,?,?,?,?,?)",
                    (
                        "Pump",
                        self.t - day * 86400,
                        "edge:unit",
                        dump(dict(seconds=86400, flags=0)),
                        "{}",
                        str(day),
                    ),
                )
        with self.assertRaises(ValueError):
            c("review_packet", self.x)
        r = c(
            "proof",
            dict(
                self.x,
                kind="pilot",
                sha256=sha("pilot"),
                summary="test",
                reference="fixture",
                days=90,
                missed=0,
                downtime_min=0,
            ),
        )
        c("judge", dict(id=r["id"], decision="Accepted", comment="fixture"), "reviewer")
        data = c("review_packet", self.x)
        with self.assertRaises(ValueError):
            witness.sign(data, Ed25519PrivateKey.generate())
        sig = witness.sign(data, key)
        with self.assertRaises(ValueError):
            c("accept_opinion", dict(self.x, opinion=dict(sig, signature="ab")))
        c("accept_opinion", dict(self.x, opinion=sig))
        self.assertEqual(c("review_status", self.x)["digest"], sha(data))
        with self.s.db:
            self.s.sql("UPDATE samples SET result='[1]' WHERE uid='0'")
        with self.assertRaises(ValueError):
            c("review_status", self.x)
        with self.s.db:
            self.s.sql("DELETE FROM samples WHERE uid='0'")
        with self.assertRaises(ValueError):
            c("review_packet", self.x)
        d = Store(demo=True)
        self.addCleanup(d.db.close)
        with self.assertRaises(PermissionError):
            d.call("review_packet", self.x)

    def test_booking(self):
        c = self.s.call
        with self.s.db:
            self.s.sql("INSERT INTO users(name,role) VALUES('A','technician')")
            self.s.sql("INSERT INTO parts VALUES('Mill','SKU',2,0,1)")
            self.s.open_job(
                "Pump",
                dict(
                    source="manual",
                    part="SKU",
                    history=[],
                    confirmed=True,
                    cause="Wear",
                ),
            )
        w = dict(
            start=self.t + 600,
            end=self.t + 7200,
            capacity=1,
            crew=[dict(tech="A", families=["Pump"])],
        )
        params = dict(request=dict(site="Mill", shifts=[w], budget_inr=500))
        plan = c("water_plan", params)
        self.assertEqual(plan["spend_inr"], 500)
        with self.assertRaises(PermissionError):
            c("book_plan", dict(params, digest=plan["digest"]), "A", "technician")
        with self.s.db:
            self.s.sql("UPDATE parts SET qty=1")
        with self.assertRaises(ValueError):
            c("book_plan", dict(params, digest=plan["digest"]))
        self.assertEqual(self.s.jobs()[0]["status"], "Review")
        with self.s.db:
            self.s.sql("UPDATE parts SET qty=2")
        c("book_plan", dict(params, digest=plan["digest"]), "Mary", "engineer")
        self.assertEqual(self.s.jobs()[0]["status"], "Scheduled")
        self.assertEqual(self.s.one("SELECT qty FROM parts")["qty"], 1)
        self.assertFalse(c("water_plan", params)["assignments"])
        with self.assertRaises(ValueError):
            c("book_plan", dict(params, digest=plan["digest"]))

    def test_tenant_required(self):
        with patch.dict(os.environ, NT_TENANT="example"):
            with self.assertRaises(PermissionError):
                self.s.call("oem_grant", {})
