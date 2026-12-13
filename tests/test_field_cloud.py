import json
import time
import unittest
from unittest.mock import patch

from lab.fleet import network
from lab.fleet.edge import mac
from lab.fleet.store import Store, dump


class Sites(unittest.TestCase):
    def setUp(self):
        self.s = Store()
        self.addCleanup(self.s.db.close)
        self.s.call("register", dict(id="P10", name="Pump", family="P4", site="West"))
        self.s.call(
            "ingest",
            dict(
                asset="P10",
                t=int(time.time()),
                reading=dict(
                    seconds=15,
                    kw=1.4,
                    rpm=1300,
                    temp_c=47,
                    amps=3,
                    vibration_mg=12,
                    flags=2,
                ),
            ),
        )

    def test_rollup(self):
        hub = Store()
        self.addCleanup(hub.db.close)
        key = network.enroll(hub, "West")["secret"]
        packet = dump(network.snapshot(self.s, "West")).encode()
        self.assertNotIn(b"P10", packet)
        with self.assertRaises(PermissionError):
            network.receive(hub, "West", "00", packet)
        self.assertEqual(network.receive(hub, "West", mac(key, packet), packet), b"OK")
        with self.assertRaises(ValueError):
            network.receive(hub, "West", mac(key, packet), packet)
        leaking = dump(dict(**json.loads(packet), raw="extra")).encode()
        with self.assertRaises(ValueError):
            network.receive(hub, "West", mac(key, leaking), leaking)
        with patch("time.time", return_value=time.time() + 901):
            self.assertTrue(hub.call("network")["peers"][0]["expired"])
        network.enroll(hub, "West", True)
        self.assertFalse(hub.call("network")["peers"])
        with self.assertRaises(ValueError):
            network.publish(self.s, "West", "http://example.invalid/sites", key)

    def test_offline_conflict_and_receipt(self):
        def call(op, p=None):
            return self.s.call(op, p, "t01", "technician")

        pack = call("field")
        j = pack["jobs"][0]
        p = dict(
            token="first",
            job=j["id"],
            asset=j["asset"],
            revision=j["revision"],
            owner="t01",
            installation=pack["installation"],
            action="inspect",
            confirmed=True,
            text="Field inspection",
        )
        with self.assertRaises(PermissionError):
            self.s.call("sync", p, "other", "technician")
        with self.assertRaises(PermissionError):
            self.s.call("sync", p, "t01", "viewer")
        self.assertEqual(call("sync", p)["result"], "accepted")
        self.assertEqual(call("sync", p)["result"], "already accepted")
        self.assertEqual(len(self.s.jobs()[0]["history"]), 1)
        for kw in [
            dict(token="late"),
            dict(text="altered"),
            dict(token="bad", action="approve"),
        ]:
            with self.assertRaises(ValueError):
                call("sync", {**p, **kw})
