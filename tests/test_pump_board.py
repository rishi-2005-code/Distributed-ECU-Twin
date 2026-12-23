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
