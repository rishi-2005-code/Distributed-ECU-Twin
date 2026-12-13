import binascii
import io
import json
import os
import select
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np

from lab.__main__ import main
from lab.bench import audit, decode, inspect, record, serial_rows, series
from lab.data import ROOT
from lab.life import features, read


def modify(line, index, reading):
    cols = line.split(b",")[:-1]
    cols[index] = str(reading).encode()
    body = b",".join(cols)
    return body + b",%04X\n" % binascii.crc_hqx(body, 0xFFFF)


class Recorder(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = subprocess.check_output(
            [str(ROOT / "build/recorder_test"), "fixture"]
        )
        cls.rows = cls.raw.splitlines(keepends=True)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.meta = dict(
            mode="rotation", asset="test", origin="synthetic", seconds=3, hours=None
        )

    def cli(self, *args):
        with (
            patch.object(sys, "argv", ["lab", "bench", *map(str, args)]),
            redirect_stdout(io.StringIO()) as output,
        ):
            main()
            return json.loads(output.getvalue())

    def test_demo(self):
        folder = self.path / "demo"
        r = self.cli("demo", "--out", folder)
        self.assertEqual(self.cli("audit", folder), r)
        self.assertEqual(r["meta"]["origin"], "synthetic")
        self.assertAlmostEqual(r["metrics"]["vibration_mg"], 10, delta=0.1)
        self.assertEqual(r["metrics"]["mean_power_w"], 0.24)
        with self.assertRaises(ValueError):
            series([folder], self.path / "active.csv")
        with self.assertRaises(FileExistsError):
            self.cli("demo", "--out", folder)
        (folder / "samples.csv").write_text("changed")
        with self.assertRaises(ValueError):
            audit(folder)

    def test_plant_review(self):
        from lab.plant_review import CHANNELS, review

        p = self.path / "synthetic"
        self.cli("demo", "--out", p)
        with self.assertRaisesRegex(ValueError, "Synthetic"):
            review([p])
        fake = self.path / "mock"
        report = record(fake, dict(self.meta, origin="serial"), self.rows)
        with self.assertRaisesRegex(ValueError, "distinct"):
            review([fake, fake])
        csv = self.path / "reference.csv"
        header = "raw_sha256," + ",".join(CHANNELS) + "\n"
        csv.write_text(header + report["raw_sha256"] + ",1800,27,6,0.04,10\n")
        result = review([fake], reference=csv)
        self.assertIn("Bench idle capture", result["missing"])
        self.assertNotIn("Independent instrument comparison", result["missing"])
        self.assertAlmostEqual(
            result["bench"][0]["measured_minus_reference"]["bus_v"], 0, delta=0.1
        )
        csv.write_text(header + "other,1,2,3,4,5\n")
        with self.assertRaisesRegex(ValueError, "does not match"):
            review([fake], reference=csv)

    def test_bad_frames(self):
        with self.assertRaises(ValueError):
            decode(self.rows[0][1:])
        for i, v in [(9, 1), (2, "nan"), (1, 999), (0, 20), (7, 10), (1, "bad")]:
            bad = self.rows.copy()
            bad[10] = modify(bad[10], i, v)
            with self.assertRaises(ValueError):
                inspect(b"".join(bad), self.meta)
        for data in [
            self.raw[:-1],
            b"".join(self.rows[:-5]),
            b"".join(modify(q, 6, 0) for q in self.rows),
        ]:
            with self.assertRaises(ValueError):
                inspect(data, self.meta)
        idle = dict(self.meta, mode="idle")
        with self.assertRaises(ValueError):
            inspect(self.raw, idle)
        stationary = b"".join(
            modify(modify(modify(q, 2, 0), 7, 0), 8, 0) for q in self.rows
        )
        self.assertEqual(inspect(stationary, idle)[1]["bus_v"], 0)
        with self.assertRaises(ValueError):
            inspect(stationary, self.meta)

    def test_wrong_board(self):
        with patch("lab.bench.serial.Serial") as port, patch("lab.bench.time.sleep"):
            fake = port.return_value.__enter__.return_value
            fake.readline.return_value = b"ID drive\n"
            with self.assertRaises(ValueError):
                list(serial_rows("virtual", 3))
            fake.write.assert_called_once_with(b"?")
            fake.readline.side_effect = [b"ID recorder-v1\n", b""]
            with self.assertRaises(RuntimeError):
                record(self.path / "interrupted", self.meta, serial_rows("virtual", 3))
            with self.assertRaises(ValueError):
                audit(self.path / "interrupted")

    @unittest.skipUnless(os.name == "posix", "Requires a pseudo-terminal")
    def test_serial_loopback(self):
        # A software serial peer. No physical measurements leave this temporary directory.
        master, slave = os.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)

        def peer():
            if select.select([master], [], [], 10)[0] and os.read(master, 1) == b"?":
                data = memoryview(b"ID recorder-v1\r\n" + self.raw)
                while data:
                    n = os.write(master, data)
                    data = data[n:]

        thread = threading.Thread(target=peer, daemon=True)
        thread.start()
        r = self.cli(
            "capture",
            "--device",
            os.ttyname(slave),
            "--mode",
            "rotation",
            "--seconds",
            3,
            "--asset",
            "test",
            "--hours",
            1,
            "--out",
            self.path / "capture",
        )
        thread.join(2)
        self.assertFalse(thread.is_alive())
        self.assertEqual(r["metrics"]["samples"], 300)

    def test_active_series(self):
        dirs = []
        out = self.path / "active.csv"
        for i in range(6):
            rows = [modify(q, 0, i * 5000 + 10 * j) for j, q in enumerate(self.rows)]
            folder = self.path / str(i)
            record(folder, dict(self.meta, origin="serial", hours=i), rows)
            dirs.append(folder)
        with self.assertRaises(ValueError):
            series(dirs[:5] + dirs[:1], out)
        self.cli("series", *dirs[::-1], "--out", out)
        arr = read(out)["test"]
        np.testing.assert_array_equal(arr[:, 0], np.arange(6))
        self.assertEqual(len(features(arr, False)), 1)
        with self.assertRaises(ValueError):
            features(arr, True)
        manifest = dirs[0] / "session.json"
        manifest.write_text(manifest.read_text().replace('"hours": 0', '"hours": 1'))
        with self.assertRaises(ValueError):
            audit(dirs[0])
