import time
import unittest

from lab.fleet.analysis import median_remaining, quality
from lab.fleet.demo import demo
from lab.fleet.store import Store


class Operations(unittest.TestCase):
    def test_candidate_and_review(self):
        s = Store()
        self.addCleanup(s.db.close)
        k = dict(asset="A")
        s.call("register", dict(id="A", family="pump4", name="A", site="West"))
        x = dict(seconds=10, rpm=1480, amps=4, kw=2, vibration_mg=12, temp_c=43)
        t = int(time.time()) - 405
        for i in range(6):
            r = s.call("ingest", dict(**k, t=t + 10 * i, reading=x))
            self.assertEqual(r["state"], "Learning")
        model = s.call("passport", k)["models"][0]
        self.assertEqual(model["state"], "candidate")
        s.call("confirm", dict(**k, version=model["id"]))
        for i in range(6, 36):
            r = s.call("ingest", dict(**k, t=t + 10 * i, reading=x))
            self.assertEqual(r["state"], "Normal")
        self.assertEqual(
            [m["state"] for m in s.call("passport", k)["models"]],
            ["candidate", "active"],
        )
        self.assertEqual(r["version"], 1)
        for i in (36, 37):
            s.call("ingest", dict(**k, t=t + 10 * i, reading={**x, "vibration_mg": 35}))
        s.call("inspect", dict(**k, job=1, text="Confirmed", confirmed=True))
        with self.assertRaises(ValueError):
            s.call("approve", dict(**k, job=1, tech="unknown"))
        self.assertEqual(s.jobs()[0]["status"], "Review")

    def test_reopen_preserves_incident(self):
        s = demo(3)
        self.addCleanup(s.db.close)
        k = dict(asset="P-001", job=1)
        s.call("inspect", dict(**k, text="Bearing", confirmed=True))
        s.call("approve", dict(**k, tech="demo"))
        j = s.call("repair", dict(**k, text="Repaired", cost=440))
        x = j["before"].copy()
        x.pop("rise_c")
        x["seconds"] = 1
        x["hours"] = 1005
        for i in range(3):
            s.call("ingest", dict(**k, t=j["completed"] + 1 + i, reading=x))
        self.assertEqual(s.call("verify", k)["status"], "Review")
        report = s.call("pilot", dict(missed=0))
        self.assertEqual(report["repeat_checks"], 1)
        self.assertEqual(report["false_per_asset_month"], 0)
        with self.assertRaises(ValueError):
            s.call("approve", dict(**k, tech="demo"))

    def test_ages_and_meter(self):
        self.assertEqual(median_remaining([(i, True) for i in range(11)], 0), 5)
        self.assertIsNone(median_remaining([(i, False) for i in range(20)], 0))
        self.assertIsNone(median_remaining([(i, True) for i in range(20)], 13))
        self.assertIn("timing", quality(dict(flags=0, kva=3, pf=0.5, kw=3), []))
