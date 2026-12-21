import io
import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from lab.__main__ import main
from lab.fleet.demo import demo
from lab.neuro.commission import bus, commission, monitor, replies


class VirtualCommissioning(unittest.TestCase):
    def test_contract(self):
        r = commission(47)
        self.assertTrue(r["passed"])
        self.assertEqual(r["edge_cases"], 512)
        self.assertEqual(r["frames"], 545)
        self.assertEqual(r["owners"][5:12], [0, 2, 2, 2, 2, 2, 1])
        self.assertEqual(r["owners"][20:25], [0, 0, 0, 1, 0])
        with patch("lab.neuro.commission.replies", return_value=["mismatch"]):
            bad = commission()
        self.assertFalse(bad["passed"])
        self.assertEqual(bad["first_failure"]["input"], "RESET-VOTER")
        self.assertEqual(
            replies(["H 0 4 4", "H 0 4 4", "H 2 4 4"]),
            ["V 0 1 4", "V 0 0 0", "V 2 0 0"],
        )

    def test_monitor(self):
        raw = dict(id=304, seq=255, us=11000, profile="plant", bytes=64)
        r = monitor([raw, dict(raw, seq=0, us=21000)], "plant")
        self.assertFalse(r["findings"])
        hits = monitor([raw, raw, dict(raw, id=9, bytes=21)], "other")["counts"]
        self.assertEqual(hits["configuration mismatch"], 3)
        self.assertIn("early or repeated", hits)
        self.assertIn("unregistered source", hits)
        self.assertIn("unexpected payload size", hits)
        self.assertGreater(bus(period=50)[1]["deadline_overrun_us"], 0)
        with self.assertRaises(ValueError):
            monitor([dict(raw, us=-1)], "plant")

    def test_cli(self):
        out = io.StringIO()
        with (
            patch.object(sys, "argv", ["lab", "neuro", "commission", "--strict"]),
            redirect_stdout(out),
            self.assertRaises(SystemExit) as err,
        ):
            main()
        self.assertEqual(err.exception.code, 1)
        self.assertEqual(
            [v["passed"] for v in json.loads(out.getvalue())["cases"]],
            [True, True, True, False],
        )

    def test_readonly(self):
        s = demo()
        self.addCleanup(s.db.close)
        head = s.audit()["head"]
        r = s.call("neuro", role="viewer")
        self.assertTrue(r["firmware"]["passed"])
        self.assertEqual(head, s.audit()["head"])
        with self.assertRaises(ValueError):
            s.call("neuro", {"device": "bad"})
        answer = s.call("ask", dict(asset="P-001", question="Explain this trend"))
        self.assertIn("T1", [r["id"] for r in answer["references"]])
        self.assertIn("reading", answer["evidence"])

    def test_copilot_source_selection(self):
        fleet = demo(6)
        self.addCleanup(fleet.db.close)
        selected = []

        def record(result, model):
            selected.append([r["id"] for r in result["references"]])
            return result

        with patch.dict(os.environ, {"FLEET_OLLAMA": "local"}), patch(
            "lab.fleet.services.summarize", side_effect=record
        ):
            trend = fleet.call("ask", dict(asset="P-001", question="Explain this trend"))
            self.assertGreater(len(trend["references"]), 1)
            fleet.call("ask", dict(asset="P-001", question="Find similar repairs"))
            issue = fleet.call("ask", dict(asset="M-005", question="Why this flag?"))
        self.assertEqual(selected, [["T1"], ["M04"]])
        self.assertNotIn("T1", [r["id"] for r in issue["references"]])
        self.assertIn("Device fault mask", issue["answer"])
