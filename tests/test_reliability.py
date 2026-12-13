import time
import unittest
from unittest.mock import patch

from lab.fleet.demo import demo
from lab.fleet.store import Store


class Reliability(unittest.TestCase):
    def setUp(self):
        self.s = Store()
        self.addCleanup(self.s.db.close)
        self.t = int(time.time()) - 200
        self.s.call(
            "register",
            dict(id="P", family="P4", site="West", name="P", expected_seconds=10),
        )
        for _ in range(6):
            self.put()
        self.s.call("confirm", dict(asset="P", version=1))

    def put(self, v=12, load=70, flags=0):
        self.t += 10
        return self.s.call(
            "ingest",
            dict(
                asset="P",
                t=self.t,
                reading=dict(
                    seconds=10,
                    kw=2,
                    rpm=1480,
                    amps=4,
                    temp_c=46,
                    vibration_mg=v,
                    load_pct=load,
                    hours=1004,
                    flags=flags,
                ),
            ),
        )

    def test_transfer_and_independent_alerts(self):
        self.assertEqual(self.put(100)["state"], "Urgent")
        for _ in range(6):
            transferred = self.put(100, 80)
            self.assertEqual(transferred["state"], "Urgent")
            self.assertIn("transfer_from", transferred)
        self.assertEqual(len(self.s.summary("P", True)["models"]), 1)
        self.put(flags=1)
        self.put(flags=1)
        self.assertEqual({j["part"] for j in self.s.jobs()}, {"MOUNT", "SENSOR"})
        self.assertEqual(len(self.s.jobs()), 2)
        self.assertEqual(self.put(12, 80)["state"], "Learning")

    def test_watchdog(self):
        with patch("time.time", return_value=self.t + 45):
            self.assertEqual(self.s.tick(), 1)
            self.assertEqual(self.s.tick(), 0)
            self.assertIn(
                "Offline",
                self.s.call(
                    "ask", dict(asset="P", question="Which assets need inspection?")
                )["answer"],
            )
            self.assertEqual(self.s.jobs()[0]["source"], "watchdog")
        self.t += 50
        for i in range(3):
            with patch("time.time", return_value=self.t + 10):
                self.put()
                self.assertEqual(
                    self.s.jobs()[0]["status"], "Closed" if i == 2 else "Review"
                )
        self.assertTrue(self.s.audit())

    def test_matched_forecast(self):
        s = demo()
        self.addCleanup(s.db.close)
        urgent, normal = (s.summary(k) for k in ("P-001", "P-016"))
        self.assertEqual(urgent["reading"]["hours"], normal["reading"]["hours"])
        self.assertGreater(urgent["risk"]["720"], normal["risk"]["720"])
        self.assertLess(urgent["median_remaining_h"], normal["median_remaining_h"])
        print("720-hour synthetic risks", urgent["risk"]["720"], normal["risk"]["720"])
        self.put()
        # A future landmark must not be used to stratify a past observation.
        self.s.call(
            "cohort",
            dict(
                histories=[
                    dict(
                        id="h" + str(i),
                        family="P4",
                        condition="Normal",
                        at_hours=1100,
                        hours=1500,
                        failed=True,
                    )
                    for i in range(12)
                ]
            ),
        )
        self.assertIsNone(self.s.summary("P")["risk"]["720"])
        with self.assertRaises(ValueError):
            self.s.call(
                "cohort",
                dict(
                    histories=[
                        dict(
                            id="bad",
                            family="P4",
                            condition="Urgent",
                            at_hours=501,
                            hours=500,
                            failed=True,
                        )
                    ]
                ),
            )

    def test_drift(self):
        for _ in range(12):
            self.put(13.8)
        self.assertIn("vibration_mg", self.s.summary("P", True)["drift"]["review"])
