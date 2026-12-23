"""Temporary records here deliberately exercise the gate without creating field evidence."""

import hashlib
import time
import unittest
from unittest.mock import AsyncMock, patch

from lab.fleet.store import Store, dump, sha
from lab.pilot import field, ledger
from lab.pilot.field import DAY


class Trial(unittest.TestCase):
    def setUp(self):
        self.s = Store()
        self.addCleanup(self.s.db.close)
        self.key = "T1"
        self.s.call(
            "register",
            dict(id="T1", name="Test", family="pump", site="X", expected_seconds=86400),
        )
        self.t = int(time.time()) - 60

    def proof(self, kind, **extra):
        return self.s.call(
            "proof",
            dict(
                asset=self.key,
                kind=kind,
                sha256=sha(kind),
                reference="source",
                summary="Fixture",
                **extra,
            ),
            "author",
        )

    def accept(self, row, actor="reviewer"):
        return self.s.call(
            "judge", dict(id=row["id"], decision="Accepted", comment="Fixture"), actor
        )

    def test_physical_required_and_ninety_days(self):
        for kind in ("serial-test", "opc-test"):
            with self.assertRaises(ValueError):
                self.proof(kind)
        with patch("time.time", return_value=self.t - 90 * DAY):
            for kind in field.REQUIRED:
                with self.s.db:
                    row = ledger.insert(
                        self.s,
                        self.key,
                        kind,
                        "test",
                        dict(reference="Test", summary="Test"),
                        sha(kind),
                    )
                self.accept(row)
        with self.s.db:
            for i in range(90):
                self.s.sql(
                    "INSERT INTO samples VALUES(?,?,?,?,?,?)",
                    (
                        "T1",
                        self.t - (89 - i) * DAY,
                        "edge:lab" if i else "manual",
                        dump(dict(seconds=DAY, flags=0)),
                        "{}",
                        str(i),
                    ),
                )
        proofs = ledger.records(self.s, self.key)
        self.assertEqual(field.window(self.s, self.key, proofs)["complete"], 89)
        with self.assertRaises(ValueError):
            self.proof("pilot", days=90, downtime_min=0, missed=0)
        with self.s.db:
            self.s.sql("UPDATE samples SET source='edge:lab'")
        self.assertFalse(field.window(self.s, self.key, proofs, self.t - 1)["ready"])
        row = self.proof("pilot", days=90, downtime_min=0, missed=0)
        with self.s.db:
            self.s.sql("DELETE FROM samples WHERE uid='10'")
        with self.assertRaises(ValueError):
            self.accept(row)

    def test_independent_meter(self):
        self.accept(self.proof("baseline"))
        for i in range(2):
            with self.s.db:
                self.s.add(
                    self.key,
                    self.t + (i - 1) * DAY,
                    dict(
                        seconds=DAY,
                        rpm=1400,
                        flow_m3h=10,
                        load_pct=50,
                        head_m=10,
                        kw=5 - i,
                        temp_c=45,
                        amps=6,
                        vibration_mg=8,
                    ),
                    "test",
                )
        row = self.proof(
            "savings", days=1, tariff=6, cost=10, intervention=self.t - DAY
        )
        self.accept(row)
        c = ledger.records(self.s, self.key)[0]["body"]["comparison"]
        sheet = dict(
            asset="T1",
            serial="independent",
            uncertainty_kwh=1,
            bands=[
                dict(
                    id=c["band_ids"][0],
                    before_kwh=120,
                    after_kwh=96,
                    before_m3=240,
                    after_m3=240,
                )
            ],
            **{k: c[k] for k in ("start", "end", "intervention", "tariff", "cost")},
        )

        def submit(actor):
            d = dump(sheet)
            return self.s.call(
                "proof",
                dict(
                    asset="T1",
                    kind="meter",
                    reference="ref",
                    summary="test",
                    document=d,
                    sha256=hashlib.sha256(d.encode()).hexdigest(),
                    claim=row["id"],
                ),
                actor,
            )

        with self.assertRaises(PermissionError):
            submit("author")
        sheet["bands"][0]["after_kwh"] = 80
        with self.assertRaises(ValueError):
            submit("assessor")
        sheet["bands"][0]["after_kwh"] = 96
        ticket = submit("assessor")
        for who in ("author", "reviewer", "assessor"):
            with self.assertRaises(PermissionError):
                self.accept(ticket, who)
        self.accept(ticket, "external")
        self.assertEqual(
            ledger.records(self.s, self.key)[0]["body"]["meter"]["lower_inr"], 128
        )
        with self.assertRaises(ValueError):
            submit("assessor")

    def test_duration(self):
        study = field.benchmark()
        self.assertEqual(study["pooled_mae_min"], 346.44)
        self.assertEqual(study["interval"]["covered"], 3)
        self.assertGreater(study["interval"]["mean_width_h"], 40)
        self.assertTrue(field.estimate([10, 12, 8], 14)["beyond_reference"])
        with self.assertRaises(ValueError):
            field.estimate([1], 0)


class Clock(unittest.IsolatedAsyncioTestCase):
    async def test_stuck(self):
        with (
            patch("lab.pilot.gateway.mapping"),
            patch("asyncio.sleep", new_callable=AsyncMock),
            patch(
                "lab.pilot.gateway.sample",
                new_callable=AsyncMock,
                return_value={"a": {"t": 1}},
            ),
            patch("lab.pilot.gateway.queue", return_value={"added": True}),
        ):
            with self.assertRaisesRegex(ValueError, "stalled"):
                await field.soak({"seconds": 1}, None, 3)
