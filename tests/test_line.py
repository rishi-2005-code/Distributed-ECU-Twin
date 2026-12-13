import json
import subprocess
import unittest

from lab.line import BINARY, compare, oee, rows, simulate


class Loopback:
    def write(self, b):
        _, node, t, *_ = b.decode().split()
        self.packet = f"R {node} {t} 0 1".encode()

    def readline(self, n):
        return self.packet


class Line(unittest.TestCase):
    def test_cascade_and_balance(self):
        r = simulate()
        self.assertTrue(r["best"]["overflow_m3"] > 0)
        times = {e["label"]: e["minute"] for e in r["cascade"]}
        self.assertLess(times["Screen backs up"], times["Buffer blocks pumps"])
        self.assertLess(times["Buffer blocks pumps"], times["Overflow"])
        self.assertGreaterEqual(r["delta_inr"], 0)
        self.assertGreaterEqual(r["best"]["good_m3"], r["options"][0]["good_m3"])
        self.assertGreater(simulate(mask=1 | 4)["best"]["backup_minutes"], 0)
        self.assertEqual(simulate(mask=0)["best"]["overflow_m3"], 0)

        self.assertFalse(simulate(mask=0)["cascade"])
        self.assertEqual(simulate(duration=180)["best"]["overflow_m3"], 0)

    def test_campaign(self):
        r = json.loads(subprocess.check_output([BINARY, "4096"]))
        self.assertEqual(r["minutes"], 4096 * 1440)
        self.assertLess(r["max_balance_error_m3"], 1e-7)

    def test_reply(self):
        r = rows(mask=128, start=0)
        r[0]["demand"] = 0
        self.assertEqual(compare(r[:1], [Loopback() for _ in range(4)]), 4)
        r[0]["demand"] = 2
        with self.assertRaises(ValueError):
            compare(r[:1], [Loopback()])

    def test_production(self):
        self.assertAlmostEqual(oee(60, 45, 100, 70, 65)["oee"], 0.65)
        self.assertIsNone(oee(60, 0, 100, 0, 0)["performance"])
        with self.assertRaises(ValueError):
            oee(60, 45, 100, 85, 65)
