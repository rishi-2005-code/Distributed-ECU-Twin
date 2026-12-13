import io
import json
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from lab.__main__ import main
from lab.current_net import infer, study
from lab.line import BINARY, compare, exchanges, oee, rows, simulate
from lab.plant_review import review


class Loopback:
    def write(self, b):
        _, node, t, *_ = b.decode().split()
        self.packet = f"R {node} {t} 0 1".encode()

    def readline(self, n):
        return self.packet


class Line(unittest.TestCase):
    def test_cascade_and_balance(self):
        r = simulate()
        self.assertTrue(r["best"]["overflow_m3"] > 0)
        times = {e["label"]: e["minute"] for e in r["cascade"]}
        self.assertLess(times["Screen backs up"], times["Buffer blocks pumps"])
        self.assertLess(times["Buffer blocks pumps"], times["Overflow"])
        self.assertGreaterEqual(r["delta_inr"], 0)
        self.assertGreaterEqual(r["best"]["good_m3"], r["options"][0]["good_m3"])
        self.assertGreater(simulate(mask=1 | 4)["best"]["backup_minutes"], 0)
        self.assertEqual(simulate(mask=0)["best"]["overflow_m3"], 0)

        self.assertFalse(simulate(mask=0)["cascade"])
        self.assertEqual(simulate(duration=180)["best"]["overflow_m3"], 0)

    def test_campaign(self):
        r = json.loads(subprocess.check_output([BINARY, "4096"]))
        self.assertEqual(r["minutes"], 4096 * 1440)
        self.assertLess(r["max_balance_error_m3"], 1e-7)

    def test_reply(self):
        r = rows(mask=128, start=0)
        r[0]["demand"] = 0
        self.assertEqual(compare(r[:1], [Loopback() for _ in range(4)]), 4)
        r[0]["demand"] = 2
        with self.assertRaises(ValueError):
            compare(r[:1], [Loopback()])

    def test_production(self):
        self.assertAlmostEqual(oee(60, 45, 100, 70, 65)["oee"], 0.65)
        self.assertIsNone(oee(60, 0, 100, 0, 0)["performance"])
        with self.assertRaises(ValueError):
            oee(60, 45, 100, 85, 65)

    def test_receipt_requires_serial_and_matches_model(self):
        with tempfile.TemporaryDirectory() as td, redirect_stdout(io.StringIO()):
            path = Path(td) / "hil.json"
            cmd = ["lab", "plant", "--mask", "0", "--receipt", str(path)]
            with patch("sys.argv", cmd), self.assertRaises(ValueError):
                main()
            self.assertFalse(path.exists())
            with (
                patch("sys.argv", cmd + ["--devices", "virtual"]),
                patch("serial.Serial") as serial,
                patch("lab.line.time.sleep"),
            ):
                port = serial.return_value.__enter__.return_value
                # For this run reply using the actual policy selected by the comparator.
                policy = simulate(mask=0)["best"]["policy"]
                port.readline.side_effect = [b"ID process-hil-v1\n"] + [
                    (" ".join(e) + "\n").encode()
                    for _, _, e in exchanges(rows(policy=policy), 1)
                ]
                main()
            inventory = review([], path)
            self.assertIn("Four-board distributed replay", inventory["missing"])
            self.assertEqual(inventory["serial_replay"]["replies"], 1440)
            r = json.loads(path.read_text())
            r["scenario"]["mask"] = 256
            path.write_text(json.dumps(r))
            with self.assertRaisesRegex(ValueError, "differs"):
                review([], path)
            self.assertEqual(len(review([])["missing"]), 4)

    def test_firmware_addressing_and_current_replay(self):
        # Actual ESP32 setup and loop with Serial replaced by a host stream.
        packets = ["ID", "Q 9 0 0 0 0 0 0 0 0", "M -1 0 0 0 0 0 0 0"]
        expected = ["ID process-hil-v1"] * 2
        for width, mask in [(1, 16), (4, 5)]:
            for _, frame, reply in exchanges(rows(mask=mask), width):
                packets.append(frame)
                expected.append(" ".join(reply))
        for i in range(240):
            x = infer(study(i + 7460, i % 4))
            packets.append("M " + " ".join(map(str, x["features"])))
            expected.append("N " + " ".join(map(str, [x["index"], *x["logits"]])))
        result = subprocess.run(
            [BINARY.with_name("line_loop")],
            input="\n".join(packets) + "\n",
            text=True,
            check=True,
            capture_output=True,
            timeout=15,
        )
        self.assertEqual(result.stdout.splitlines(), expected)
