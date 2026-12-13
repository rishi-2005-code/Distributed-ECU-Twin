import subprocess
import unittest
from unittest.mock import patch

from lab.data import ROOT
from lab.fleet.rtu import crc, decode, poll, query
from lab.fleet.store import Store


class Recorder(unittest.TestCase):
    def test_frame(self):
        self.assertEqual(crc(b"123456789"), 0x4B37)
        for unit in (0, 248):
            with self.assertRaises(ValueError):
                query(unit)
        self.assertEqual(crc(query(1)), 0)
        response = bytes.fromhex(
            subprocess.check_output([ROOT / "build/rtu_test"], text=True)
        )
        t, x = decode(response, 1)
        self.assertEqual(t, 1700000000)
        self.assertEqual((x["kw"], x["hours"], x["flow_m3h"]), (4.5, 650, 20))
        for invalid in (response[:-1], response[:-1] + bytes([response[-1] ^ 1])):
            with self.assertRaises(ValueError):
                decode(invalid, 1)
        s = Store()
        self.addCleanup(s.db.close)
        s.call("register", dict(id="A", name="pump", family="P", site="S"))
        with patch("serial.Serial") as serial:
            io = serial.return_value.__enter__.return_value
            io.read.return_value = response
            self.assertEqual(poll(s, "A", "local", 1)["state"], "Learning")
            io.write.assert_called_once_with(query(1))
            with self.assertRaises(ValueError):
                poll(s, "A", "local", 1)
        self.assertTrue(s.summary("A")["stale"])
