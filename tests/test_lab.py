import json
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import numpy as np

from lab.data import HEADER, ROOT, SCENARIOS, parse, restore, simulate, store, write_csv
from lab.health import CLASSES, TEST, TRAIN, evaluate, forecast, predict
from lab.serialio import recording, run_hil, verify
from lab.server import payload
from lab.twin import Motor, calibrate, observe, spectrum, windows


class TestLoop(unittest.TestCase):
    def test_three_firmware_images_with_mock_bus(self):
        for case in SCENARIOS:
            with self.subTest(case=case):
                raw = subprocess.check_output(
                    [str(ROOT / "build/firmware_loop"), case], text=True
                )
                data = parse(raw)
                checks = verify(data, case, hardware=True)
                self.assertTrue(all(checks.values()), checks)

    def test_suite(self):
        for case in SCENARIOS:
            with self.subTest(case=case):
                checks = verify(simulate(case), case)
                self.assertTrue(all(checks.values()), checks)

    def test_controller_under_load(self):
        for rpm in [1450, 1800, 2150]:
            d = simulate(rpm=rpm, seed=2999840021)
            self.assertTrue(np.all(abs(d["rpm"][-100:] - rpm) < 10))
            self.assertGreater(d["bus_a"][450:500].mean(), d["bus_a"][250:285].mean())
            self.assertEqual(0, d["faults"].sum())

    def test_timeout(self):
        d = simulate("dropout")
        idx = np.flatnonzero(d["faults"])[0]
        last = np.flatnonzero(d["valid"][:idx])[-1]
        self.assertEqual(d["ms"][idx] - d["ms"][last], 50)
        self.assertTrue(np.all(d["duty"][idx:] == 0))
        self.assertTrue(np.isnan(observe(d)["rpm"][500:526]).all())

    def test_no_future_observations(self):
        d = simulate("drag")
        before = observe(d)
        d["rpm"][410:] += 100
        after = observe(d)
        np.testing.assert_equal(after["rpm"][:411], before["rpm"][:411])
        self.assertNotEqual(after["rpm"][411], before["rpm"][411])

    def test_identification(self):
        d = simulate()
        m = calibrate(d)
        self.assertTrue(1.33 < m.resistance < 1.47)
        self.assertTrue(0.000108 < m.friction < 0.000132)
        nominal = observe(d)["rpm"] - d["rpm"]
        fitted = observe(d, m)["rpm"] - d["rpm"]
        self.assertLess(np.mean(abs(fitted[-300:])), np.mean(abs(nominal[-300:])))
        with self.assertRaises(ValueError):
            calibrate(simulate(seconds=1))
        with self.assertRaises(ValueError):
            Motor(resistance=-1)

    def test_fft(self):
        f, a = spectrum(3 + 17 * np.sin(2 * np.pi * 30 * np.arange(100) / 100))
        self.assertEqual(f[a.argmax()], 30)
        self.assertAlmostEqual(a.max(), 17, places=1)

    def test_no_features_on_bad_measurements(self):
        d = simulate("sensor")
        ends, x = windows(d, observe(d))
        self.assertTrue(len(x) > 0 and ends.max() < 500)
        self.assertEqual(predict([]), [])

    def test_limits(self):
        for opts in [
            {"case": "other"},
            {"seconds": -1},
            {"rpm": 5000},
            {"seed": -1},
        ]:
            with self.assertRaises(ValueError):
                simulate(**opts)


class TestHealth(unittest.TestCase):
    def test_classification(self):
        self.assertFalse(set(TRAIN) & set(TEST))
        for case in CLASSES:
            d = simulate(case)
            _, x = windows(d, observe(d))
            self.assertEqual(predict(x[-1:])[0]["label"], case)

    def test_benchmark(self):
        score = evaluate(True)
        self.assertEqual(sum(map(sum, score["confusion"])), score["test_windows"])
        self.assertGreater(score["hybrid_macro_f1"], 0.85)

    def test_trend(self):
        d = simulate("imbalance")
        ends, x = windows(d, observe(d))
        k = np.searchsorted(ends, 999)
        self.assertTrue(0 < forecast(x[:k], ends[:k], d["ms"]) < 10)
        self.assertIsNone(forecast(x, ends, d["ms"]))

    def test_serialization(self):
        for name in ("dropout", "sensor", "healthy"):
            d = simulate(name)
            obj = payload(d, "Test")
            self.assertNotIn("NaN", json.dumps(obj, allow_nan=False))


class TestCapture(unittest.TestCase):
    def test_replay(self):
        d = simulate("heat")
        with TemporaryDirectory() as folder:
            db = Path(folder) / "data.sqlite"
            filename = Path(folder) / "readings.csv"
            write_csv(d, filename)
            logged = parse(filename.read_text())
            key = store(logged, "test", db)
            loaded = restore(db, key)
            for col in d:
                np.testing.assert_array_equal(d[col], loaded[col])
            with self.assertRaises(ValueError):
                restore(db, 999)

    def test_invalid_input(self):
        row = "0,1,100,20,35,12,1,8,0,1,0,0,0,0,0"
        for rows in [
            [],
            [row, row],
            ["nan" + row[1:]],
            [row + "1,1"],
            [row.replace(",20,", ",nan,")],
            [row.replace("8,0,1", "8,0,3")],
        ]:
            with self.assertRaises(ValueError):
                recording(rows)
        with self.assertRaises(ValueError):
            parse(HEADER.replace("rpm", "bad") + "\n" + row)

    def test_identity_guard(self):
        with (
            TemporaryDirectory() as tmp,
            patch("lab.serialio.open_port") as mock,
            patch("lab.serialio.time.sleep"),
            patch("lab.serialio.query", side_effect=["ID plant", "ID drive"]),
        ):
            with self.assertRaises(RuntimeError):
                run_hil("p", "c", "g", ["jam"], Path(tmp) / "hil")
            mock.return_value.__enter__.return_value.write.assert_not_called()

    def test_bad_timing_fails(self):
        d = simulate()
        d["ms"] *= 2
        self.assertFalse(verify(d, "healthy", hardware=True)["gateway_cadence"])

    def test_expected_initial_hil_stop(self):
        for name in ["healthy", "sensor", "jam"]:
            d = simulate(name)
            d["faults"][:60] = 256
            d["state"][:60] = 2
            d["duty"][:60] = 0
            self.assertTrue(all(verify(d, name, hardware=True).values()))
            self.assertFalse(verify(d, name)["no_early_trip"])

    def test_no_duplicate_ports(self):
        with self.assertRaises(ValueError):
            run_hil("p", "g", "g", [], Path("."))
