import csv
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from lab.__main__ import main
from lab.adaptive import track
from lab.assistant import retrieve, summarize
from lab.data import ROOT, SCENARIOS, simulate, write_csv
from lab.edge import train
from lab.hydraulics import evaluate_uci
from lab.life import COLUMNS as LIFE_COLUMNS
from lab.life import evaluate, features, synthetic
from lab.network import checksum, decode, decode_file
from lab.qualification import campaign, diagnostics, score_recordings
from lab.release import digest, sign, verify
from lab.rotating import analyze, burst, pump, read_burst
from lab.serialio import COMMANDS
from lab.server import extensions, payload
from lab.twin import current_window


class Experiments(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)

    def test_cli_roundtrip(self):
        def invoke(*args):
            with (
                redirect_stdout(io.StringIO()) as output,
                patch.object(sys, "argv", ["lab", *map(str, args)]),
            ):
                main()
                return json.loads(output.getvalue())

        trace = self.path / "log.csv"
        db = self.path / "sessions.sqlite"
        response = invoke("run", "drag", "--out", trace, "--db", db)
        self.assertEqual(response["latest_advisory"][0]["label"], "drag")
        self.assertEqual(
            invoke("run", "--session", 1, "--db", db, "--out", self.path / "copy.csv")[
                "source"
            ],
            "replay",
        )
        self.assertEqual(invoke("audit", "--csv", trace)["invalid"], 0)
        self.assertTrue(invoke("ask", "drag", "--csv", trace)["references"])
        self.assertEqual(
            invoke("track", "--csv", trace, "--out", self.path / "estimated.csv")[
                "samples"
            ],
            2400,
        )
        burst_file = self.path / "pump.csv"
        self.assertEqual(
            invoke("pump", "valve", "--burst", burst_file)["profile"], "valve"
        )
        self.assertEqual(invoke("spectrum", burst_file)["sample_hz"], 6400)
        self.assertEqual(len(invoke("decode", ROOT / "hardware/capture.csv")), 5)
        self.assertEqual(invoke("life")["test_assets"], 12)

    def test_edge_training(self):
        tree = self.path / "tree.hpp"
        report = train(tree)
        self.assertLessEqual(report["nodes"], 63)
        self.assertGreater(report["held_out_macro_f1"], 0.85)
        self.assertIn("inline uint8_t classify", tree.read_text())

    def test_estimator(self):
        ref = track(simulate("healthy"))
        wear = track(simulate("drag"))
        hot = track(simulate("winding"), method="ukf")
        self.assertGreater(wear["b_uNms"][-1], 2.1 * ref["b_uNms"][-1])
        self.assertGreater(hot["r_ohm"][-1], 1.45 * ref["r_ohm"][-1])
        self.assertAlmostEqual(hot["rpm"][-1], 1800, delta=8)
        self.assertAlmostEqual(ref["r_ohm"][-1], 1.4, delta=0.1)
        self.assertLess(abs(wear["r_ohm"][-1] - ref["r_ohm"][-1]), 0.08)

    def test_reset_and_causality(self):
        d = simulate("healthy", seconds=5)
        pred = track(d)
        d["seq"][371] += 3
        drift = track(d)
        np.testing.assert_array_equal(pred["rpm"][:371], drift["rpm"][:371])
        self.assertTrue(np.isnan(drift["rpm"][372]))
        self.assertEqual(drift["updates"][373], 0)
        d["valid"][420] = 0
        self.assertTrue(np.isnan(track(d, method="ukf")["power_w"][420:422]).all())

    def test_pump_energy_balance(self):
        p = pump()
        self.assertTrue(1400 < p["rpm"][-1] < 1500)
        self.assertLess(p["water_w"][-1], p["input_w"][-1])
        self.assertLess(pump("valve")["flow_lps"][-1], p["flow_lps"][-1])
        self.assertGreater(pump("valve")["head_m"][-1], p["head_m"][-1])
        self.assertGreater(pump("friction")["line_a"][-1], p["line_a"][-1])
        self.assertLess(pump("sag")["rpm"][-1], p["rpm"][-1])

    def test_fast_acquisition(self):
        d = burst("bearing")
        f = self.path / "daq.csv"
        np.savetxt(
            f,
            np.column_stack(list(d.values())),
            delimiter=",",
            header=",".join(d),
            comments="",
        )
        a = analyze(read_burst(f))
        self.assertAlmostEqual(
            a["envelope_peak"][0], 3.6 * d["rpm"][0] / 60, delta=0.25
        )
        self.assertAlmostEqual(a["shaft_order"][0], 1, delta=0.03)
        self.assertEqual(len(a["haar_energy"]), 6)
        self.assertAlmostEqual(
            np.argmax(np.mean(a["stft_mg"], axis=1)) * a["max_hz"] / 64, 1450, delta=50
        )
        self.assertTrue(all(b["dbc"] < -60 for b in a["sidebands"]))
        self.assertTrue(
            all(-24 < b["dbc"] < -21 for b in analyze(burst("rotor"))["sidebands"])
        )

    def test_daq_rejects_missing_or_unresolved_samples(self):
        d = burst()
        d["rpm"][:] = 1499
        self.assertEqual(analyze(d)["sidebands"], [])
        d["s"][300] += 1
        with self.assertRaises(ValueError):
            analyze(d)
        d = burst(fs=1000)
        with self.assertRaises(ValueError):
            analyze(d)
        d = burst()
        d["ia"][200] = np.nan
        with self.assertRaises(ValueError):
            analyze(d)

    def test_hil_wire_protocol(self):
        self.assertEqual(set(COMMANDS), set(SCENARIOS))
        self.assertEqual(campaign(self.path / "result.csv", 1)["passed"], 11)
        with self.assertRaises(ValueError):
            campaign(self.path / "x", 13)

    def test_freeze_frame(self):
        q = diagnostics(simulate("dropout"))
        event = q["freeze_frames"][0]
        self.assertIsNone(event["now"])
        self.assertEqual(event["ms"] - event["previous"]["ms"], 50)
        self.assertIn("Telemetry timeout", event["reasons"])

    def test_stale_advisory(self):
        d = {k: v[:-2] for k, v in simulate("drag").items()}
        self.assertTrue(current_window(d, 2349))
        for key, value in [
            ("valid", 0),
            ("seq", 7),
            ("ms", 31000),
            ("state", 0),
            ("faults", 4),
        ]:
            altered = {k: v.copy() for k, v in d.items()}
            altered[key][-1] = value
            self.assertFalse(current_window(altered, 2349))
        d["seq"][-1] += 3
        self.assertIsNone(
            retrieve("drag", payload(d, "replay"))["evidence"]["advisory"]
        )
        log = self.path / "dropped.csv"
        write_csv(d, log)
        with (
            redirect_stdout(io.StringIO()) as output,
            patch.object(
                sys,
                "argv",
                [
                    "lab",
                    "run",
                    "--csv",
                    str(log),
                    "--db",
                    str(self.path / "log.db"),
                    "--out",
                    str(self.path / "copy.csv"),
                ],
            ),
        ):
            main()
        self.assertIsNone(json.loads(output.getvalue())["latest_advisory"])

    def test_scoring(self):
        write_csv(simulate("drag"), self.path / "one.csv")
        manifest = self.path / "manifest.csv"
        row = "one.csv,drag,lab-A,2026-01-01,5\n"
        manifest.write_text("file,label,machine,day,onset_s\n" + row)
        results = score_recordings(manifest)
        self.assertIsNotNone(results["records"][0]["delay_s"])
        self.assertGreater(results["healthy_scored_hours"], 0)
        manifest.write_text(manifest.read_text() + row)
        with self.assertRaises(ValueError):
            score_recordings(manifest)

    def test_life(self):
        units = synthetic()

        def save(file, items):
            with file.open("w", newline="") as f:
                w = csv.writer(f)
                w.writerow(["asset", *LIFE_COLUMNS])
                for key, a in items:
                    for row in a:
                        w.writerow([key, *row])

        data = self.path / "complete.csv"
        live = self.path / "active.csv"
        save(data, list(units.items())[1:])
        save(live, [("demo-00", units["demo-00"][:23])])
        result = evaluate(data, live)
        self.assertLess(
            result["asset_mean_mae_h"], result["median_lifetime_baseline_mae_h"]
        )
        p = result["predictions"]["demo-00"]
        self.assertTrue(
            0 <= p["interval_h"][0] <= p["estimate_h"] <= p["interval_h"][1]
        )
        with self.assertRaises(ValueError):
            evaluate(None, live)
        with self.assertRaises(ValueError):
            features(units["demo-00"][:-1], True)
        with self.assertRaises(ValueError):
            features(units["demo-00"], False)

    def test_life_no_future_features(self):
        a = synthetic()["demo-03"]
        np.testing.assert_allclose(features(a, True)[:9], features(a[:14], False))
        with self.assertRaises(ValueError):
            features(a[::-1], True)

    def test_runbook(self):
        r = retrieve(
            "check drag at constant speed", payload(simulate("drag"), "Simulation")
        )
        self.assertEqual(r["references"][0]["id"], "M01")
        r = retrieve("vibration", payload(simulate("dropout"), "Simulation"))
        self.assertIsNone(r["evidence"]["advisory"])
        self.assertEqual(r["references"][0]["id"], "M05")
        tags = {"models": [dict(name="local:latest", size=1, digest="testing")]}
        reply = dict(
            model="local:latest",
            done=True,
            response='{"excerpt":"M05-1"}',
            eval_count=10,
            total_duration=9,
        )
        with patch("lab.assistant._local", side_effect=[tags, reply]) as api:
            answer = summarize(r, "local")
            self.assertIn("[M05]", answer["unverified_local_summary"])
            self.assertIn("Keep the rig isolated", answer["unverified_local_summary"])
            self.assertEqual(api.call_args.args[1]["format"]["required"], ["excerpt"])
        for content in [
            '{"excerpt":"M05-100"}',
            '{"excerpt":"M05-1","extra":"bad"}',
            "bogus",
        ]:
            with patch(
                "lab.assistant._local",
                side_effect=[tags, dict(reply, response=content)],
            ):
                with self.assertRaises(ValueError):
                    summarize(r, "local")
        with self.assertRaises(ValueError):
            summarize(r, "external:cloud")

    def test_life_priority(self):
        q = "Can vibration predict remaining life?"
        self.assertEqual(
            retrieve(q, payload(simulate("healthy"), "Simulation"))["references"][0][
                "id"
            ],
            "M10",
        )
        self.assertEqual(
            retrieve(q, payload(simulate("dropout"), "Simulation"))["references"][0][
                "id"
            ],
            "M05",
        )

    def test_archives(self):
        invalid = self.path / "invalid.zip"
        invalid.write_bytes(b"other")
        with self.assertRaises(ValueError):
            evaluate_uci(invalid)
        result = extensions()
        self.assertEqual(len(result["pumps"]), 6)
        self.assertEqual(result["reports"]["hydraulics"]["cycles"], 2205)
        json.dumps(result, allow_nan=False)

    def test_protocols(self):
        records = decode_file(ROOT / "hardware/capture.csv")
        self.assertEqual(records[0]["signals"]["Speed"], 1800)
        self.assertEqual(records[1]["signals"]["value"], 32)
        self.assertEqual(records[3]["pgn"], 61444)
        self.assertEqual(decode("j1939", 0x18EA2201, b"")["destination"], 34)
        self.assertEqual(decode("j1939", 0x18EA2201, b"")["pgn"], 0xEA00)
        self.assertEqual(checksum(b"123456789"), 0x4B)
        for profile, i, b in [
            ("fd", 0x7FF, bytes(11)),
            ("canopen", 0x700, b"\x05"),
            ("ecu", 0x181, bytes(8)),
        ]:
            with self.assertRaises(ValueError):
                decode(profile, i, b)

    def test_release(self):
        key = Ed25519PrivateKey.generate()
        image = self.path / "firmware.bin"
        image.write_bytes(b"development fixture")
        bom = self.path / "sbom.json"
        bom.write_text(
            json.dumps(
                {
                    "bomFormat": "CycloneDX",
                    "metadata": {
                        "component": {
                            "name": "NeuroTwin-Industrial-Intelligence-controller",
                            "type": "firmware",
                            "hashes": [{"alg": "SHA-256", "content": digest(image)}],
                        }
                    },
                }
            )
        )
        signed = sign(image, "controller", 3, bom, key)

        def check(role="controller", floor=2, public=key.public_key()):
            return verify(image, role, floor, bom, public, signed)

        self.assertEqual(check()["version"], 3)
        with self.assertRaises(ValueError):
            check(floor=3)
        with self.assertRaises(ValueError):
            check(role="drive")
        with self.assertRaises(ValueError):
            check(public=Ed25519PrivateKey.generate().public_key())
        image.write_bytes(b"edited")
        with self.assertRaises(ValueError):
            check()
        signed["manifest"]["version"] = 10
        with self.assertRaises(ValueError):
            check()
