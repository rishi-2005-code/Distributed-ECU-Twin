import subprocess
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image
from scipy.io import wavfile

from lab.current_net import infer, study
from lab.data import ROOT
from lab.fleet.evidence import classify, record
from lab.fleet.store import Store
from lab.rotating import burst


class Inspection(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.dir = Path(d.name)

    def test_quantized_logits(self):
        rows = [infer(study(i + 7460, i % 4)) for i in range(240)]
        lines = "".join(" ".join(map(str, r["features"])) + "\n" for r in rows)
        out = subprocess.check_output(
            [ROOT / "build/current_net"], text=True, input=lines
        )
        self.assertEqual(
            [list(map(int, v.split())) for v in out.splitlines()],
            [[r["index"], *r["logits"]] for r in rows],
        )
        self.assertGreater(sum(r["index"] == i % 4 for i, r in enumerate(rows)), 220)
        f = self.dir / "capture.csv"
        for k, target in [("nominal", 0), ("rotor", 1)]:
            data = burst(k)
            np.savetxt(
                f,
                np.column_stack(list(data.values())),
                header=",".join(data),
                delimiter=",",
                comments="",
            )
            self.assertEqual(classify("current", f)["index"], target)

    def test_visible_and_audio(self):
        a, b = self.dir / "a.png", self.dir / "b.png"
        x = np.zeros((48, 64, 3), dtype=np.uint8)
        Image.fromarray(x).save(a)
        x[5:25, 18:32, 0] = 240
        Image.fromarray(x).save(b)
        self.assertTrue(classify("visual", b, a)["review"])
        self.assertFalse(classify("visual", a, a)["review"])
        a, b = self.dir / "a.wav", self.dir / "b.wav"
        t = np.arange(16000) / 16000
        ref = np.sin(120 * 2 * np.pi * t)
        wavfile.write(a, 16000, ref)
        wavfile.write(b, 16000, ref + 0.5 * np.sin(2 * np.pi * 1030 * t))
        self.assertEqual(classify("sound", b, a)["tone_hz"], 1030)
        self.assertFalse(classify("sound", a, a)["review"])

    def test_evidence_workflow(self):
        f = self.dir / "t.csv"
        a = np.ones((12, 18)) * 33
        np.savetxt(f, a, delimiter=",")
        ok = classify("thermal", f)
        a[:4, 2:7] = 67
        np.savetxt(f, a, delimiter=",")
        bad = classify("thermal", f)
        self.assertTrue(bad["review"])
        self.assertEqual(bad["box"], [2, 0, 7, 4])
        now = int(time.time())
        s = Store(demo=True)
        self.addCleanup(s.db.close)
        s.call("register", dict(id="P", name="Pump", family="Pump", site="West"))
        record(s, "P", now - 100, "thermal", bad, "initial")
        self.assertTrue(s.summary("P", True)["evidence"])
        job = dict(asset="P", job=1)
        s.call("inspect", dict(**job, text="verified", confirmed=True))
        s.call("approve", dict(**job, tech="test"))
        s.call("repair", dict(**job, text="repair", cost=30))
        with self.assertRaises(ValueError):
            s.call("verify", job)
        with patch("time.time", return_value=now + 120):
            record(s, "P", now + 100, "thermal", ok, "after")
            self.assertEqual(s.call("verify", job)["status"], "Closed")
