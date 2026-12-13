import tempfile
import time
import unittest
from pathlib import Path

from lab.fleet.demo import demo
from lab.fleet.operations import quality
from lab.fleet.report import daily, write


class Planning(unittest.TestCase):
    def setUp(self):
        self.s = demo()
        self.addCleanup(self.s.db.close)
        self.p = dict(site="North", tech="team")

    def test_book_and_shifts(self):
        s = self.s
        plan = s.call("allocation", self.p)
        self.assertIn(3, plan["deferred"])
        self.assertTrue(
            all(
                x["end"] <= y["start"]
                for x, y in zip(plan["assignments"], plan["assignments"][1:])
            )
        )
        item = plan["assignments"][0]
        k = dict(asset=item["asset"], job=item["job"])
        choice = dict(**k, **self.p, start=item["start"])
        with self.assertRaises(ValueError):
            s.call("book", choice)
        s.call("inspect", dict(**k, text="Verified", confirmed=True))
        self.assertEqual(s.call("book", choice)["status"], "Scheduled")
        with self.assertRaises(ValueError):
            s.call("book", choice)
        s.call("demand", dict(site="North", hourly=[-1] * 24))
        self.assertFalse(s.call("allocation", self.p)["assignments"])
        shift = dict(
            site="North",
            line="Bay-1",
            end=int(time.time()) - 86400,
            planned_min=60,
            run_min=50,
            ideal_hourly=120,
            output=90,
            accepted=84,
        )
        self.assertAlmostEqual(s.call("production", shift)["oee"], 0.7)
        with self.assertRaises(ValueError):
            s.call("production", shift)
        with self.assertRaises(PermissionError):
            s.call("production", shift, role="viewer")
        self.assertTrue(any(p["suggested"] > 0 for p in s.call("operations")["spares"]))

    def test_daily(self):
        with tempfile.TemporaryDirectory() as d:
            self.assertTrue(daily(self.s, d))
            self.assertIsNone(daily(self.s, d))
            text = next(Path(d).glob("*.html")).read_text()
            self.assertIn("Training fleet", text)
            self.assertIn("P-001", text)
            self.assertNotIn("<script", text)
            p = Path(d) / "West.html"
            write(self.s, p, "South")
            self.assertNotIn("P-001", p.read_text())
            with self.assertRaises(FileExistsError):
                write(self.s, p)
        self.assertTrue(
            quality([dict(source="edge", confirmed=i >= 20) for i in range(40)])[
                "review"
            ]
        )
