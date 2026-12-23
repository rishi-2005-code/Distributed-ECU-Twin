"""The native encoder reaches the real serial client via a disposable POSIX PTY."""

import os
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path

from lab.data import ROOT
from lab.water.bench import acquire


@unittest.skipUnless(hasattr(os, "openpty"), "Requires POSIX PTY")
class PumpSerial(unittest.TestCase):
    def test_serial(self):
        raw = subprocess.check_output([ROOT / "build/water_capture"])
        master, slave = os.openpty()
        self.addCleanup(os.close, slave)
        self.addCleanup(os.close, master)
        event = threading.Event()

        def emit():
            while not event.wait(0.15):
                os.write(master, raw)

        writer = threading.Thread(target=emit, daemon=True)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "p1.raw"
            writer.start()
            try:
                acquire(os.ttyname(slave), path, 90)
            finally:
                event.set()
                writer.join(1)
            self.assertEqual(raw, path.read_bytes())
            with self.assertRaises(FileExistsError):
                acquire(os.ttyname(slave), path, 90)
