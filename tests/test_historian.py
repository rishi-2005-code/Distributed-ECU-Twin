import json
import unittest
from unittest.mock import patch

from lab.data import ROOT
from tools import stack_test


class HistorianReadiness(unittest.TestCase):
    def test_empty_frame_and_zero_measurement(self):
        for columns in ([], [[]], [[120]], [[120], [None]], [[120], []]):
            self.assertFalse(
                stack_test.has_samples({"frames": [{"data": {"values": columns}}]})
            )
        data = {
            "frames": [{"data": {"values": []}}, {"data": {"values": [[120], [0]]}}]
        }
        self.assertTrue(stack_test.has_samples(data))
        self.assertFalse(stack_test.has_samples({**data, "error": "query failed"}))

    def test_partial_startup_then_first_write(self):
        dashboard = json.loads((ROOT / "deployment/panels/twin.json").read_text())
        query = {"dashboard": dashboard}
        ready = {
            str(p["id"]): {"frames": [{"data": {"values": [[120], [0]]}}]}
            for p in dashboard["panels"]
        }
        partial = dict(ready)
        partial[next(iter(partial))] = {"frames": [{"data": {"values": []}}]}
        with (
            patch.object(
                stack_test,
                "request",
                side_effect=[query, {"results": partial}, query, {"results": ready}],
            ) as api,
            patch.object(stack_test.time, "sleep") as wait,
        ):
            stack_test.main()
        self.assertEqual(api.call_count, 4)
        wait.assert_called_once_with(3)
