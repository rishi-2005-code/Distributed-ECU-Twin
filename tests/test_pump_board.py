import binascii
import json
import subprocess
import unittest
from pathlib import Path

from lab.water.bench import qualify


class Recorder(unittest.TestCase):
    def setUp(self):
        self.profile = json.loads(Path("hardware/pump/profile.json").read_text())
        self.raw = subprocess.check_output(["build/water_capture"])

    def test_bench(self):
        r = qualify(self.raw, self.profile)
        self.assertTrue(r["within_limits"])
        self.assertEqual(r["frames"], 90)
        self.assertEqual(r["elapsed_ms"], 8900)
        self.profile["uncertainty"][5] = 2.01
        self.assertFalse(qualify(self.raw, self.profile)["within_limits"])

    def test_wire(self):
        lines = self.raw.splitlines(True)
        for bad in (
            self.raw[:-1],
            self.raw.replace(b"P1", b"P4"),
            lines[0] + self.raw,
            lines[0] + b"".join(lines[2:]),
        ):
            with self.assertRaises(ValueError):
                qualify(bad, self.profile)
        for body in (
            b"P1,0,0,500,500,500,500,500,1000,64",
            b"P1,0,0,499,500,500,500,500,1000,0",
        ):
            bad = body + b",%04X\n" % binascii.crc_hqx(body, 0xFFFF)
            with self.assertRaises(ValueError):
                qualify(bad + b"".join(lines[1:]), self.profile)

    def test_site_separation(self):
        import time

        from lab.fleet.store import Store
        from lab.water.bench import submit

        s = Store()
        self.addCleanup(s.db.close)
        s.call("register", dict(id="R", name="Rig", family="Pump", site="Lab"))
        now = int(time.time())
        self.profile.update(
            asset="R",
            instrument="unit-test",
            valid_from=now - 300,
            expires=now + 300,
            captured_utc=now - 120,
            reference="Temporary test",
        )
        with self.assertRaises(ValueError):
            submit(s, "R", self.raw, self.profile)
        with self.assertRaises(ValueError):
            s.call(
                "proof",
                dict(
                    asset="R",
                    kind="pump-bench",
                    reference="fake",
                    summary="fake",
                    sha256="a" * 64,
                ),
            )
        # Distinct test capture in a temporary memory database. No real evidence.
        first = b"P1,0,0,501,500,500,500,500,1000,0"
        alt = (
            first
            + b",%04X\n" % binascii.crc_hqx(first, 0xFFFF)
            + self.raw.split(b"\n", 1)[1]
        )
        with self.assertRaises(ValueError):
            submit(s, "Other", alt, self.profile)
        proof = submit(s, "R", alt, self.profile)
        self.assertEqual(s.call("water", dict(asset="R"))["bench"]["status"], "Pending")
        s.call(
            "judge",
            dict(id=proof["id"], decision="Accepted", comment="unit-test"),
            "reviewer",
        )
        self.assertEqual(
            s.call("water", dict(asset="R"))["bench"]["status"], "Accepted"
        )
