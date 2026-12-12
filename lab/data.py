"""One telemetry schema for the native plant, USB gateway and CSV playback."""

import csv
import io
import sqlite3
import subprocess
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
HEADER = "ms,seq,rpm,temp_c,accel_mg,bus_v,bus_a,load_ohm,fan_rpm,valid,duty,fan,target_rpm,state,faults"
COLS = HEADER.split(",")
SCENARIOS = {
    "healthy": "Normal load changes",
    "drag": "Increasing shaft friction",
    "imbalance": "Rotor imbalance",
    "winding": "Winding resistance rise",
    "bias": "Temperature sensor drift",
    "heat": "External heat input",
    "fan": "Fan feedback loss",
    "sensor": "Sensor disconnected",
    "dropout": "CAN telemetry timeout",
    "jam": "Locked shaft",
    "brownout": "Low bus voltage",
}
FAULTS = {
    1: "Telemetry timeout",
    2: "Sensor fault",
    4: "High temperature",
    8: "Overcurrent",
    16: "Overspeed",
    32: "Fan stalled",
    64: "Undervoltage",
    128: "Stall",
    256: "Local stop",
    512: "Timing overrun",
}


def reasons(mask):
    return [label for flag, label in FAULTS.items() if int(mask) & flag]


def validate(a):
    if a.ndim != 2 or a.shape[1] != len(COLS) or len(a) < 1 or not np.isfinite(a).all():
        raise ValueError("Invalid sample count, shape or non-finite measurement")
    if (np.diff(a[:, 0]) <= 0).any():
        raise ValueError("Time must increase. Split logs at each gateway restart.")
    for col, lo, hi in [
        (0, 0, 2**32 - 1),
        (1, 0, 255),
        (9, 0, 1),
        (13, 0, 2),
        (14, 0, 1023),
    ]:
        v = a[:, col]
        if ((v < lo) | (v > hi) | (v != np.floor(v))).any():
            raise ValueError(f"Bad {COLS[col]}")
    bounds = [
        (0, 65535),
        (-327.68, 327.67),
        (-32768, 32767),
        (0, 65.535),
        (-32.768, 32.767),
        (0, 25.5),
        (0, 65535),
        (0, 1),
        (0, 1),
        (0, 1),
        (0, 2550),
    ]
    for col, (lo, hi) in enumerate(bounds, 2):
        if ((a[:, col] < lo) | (a[:, col] > hi)).any():
            raise ValueError(f"Out of range {COLS[col]}")
    if ((a[:, 13] != 1) & (a[:, 10] > 0)).any() or (
        (a[:, 13] == 1) & (a[:, 14] > 0)
    ).any():
        raise ValueError("Inconsistent state, duty or fault bits")
    return dict(zip(COLS, a.T))


def parse(text):
    first, _, rest = text.partition("\n")
    if first.strip() != HEADER:
        raise ValueError("Expected the ECU gateway CSV header")
    if not rest.strip():
        raise ValueError("Empty recording")
    return validate(
        np.loadtxt(io.StringIO(rest), delimiter=",", ndmin=2, comments=None)
    )


def simulate(case="healthy", seed=42, seconds=24, rpm=1800):
    if case not in SCENARIOS or not (
        0 <= seed <= 2**32 - 1 and 1 <= seconds <= 300 and 1000 <= rpm <= 2400
    ):
        raise ValueError("Unknown case or parameter outside the simulation range")
    exe = ROOT / "build" / "sim"
    if not exe.exists():
        raise RuntimeError("Run make build/sim first")
    raw = subprocess.check_output(
        [str(exe), case, str(seed), str(seconds), str(rpm)], text=True, timeout=20
    )
    return parse(raw)


def write_csv(data, path):
    with open(path, "w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(COLS)
        writer.writerows(zip(*(data[k] for k in COLS)))


def store(data, source, path):
    with sqlite3.connect(path) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS sessions(id INTEGER PRIMARY KEY, created REAL, source TEXT)"
        )
        db.execute(
            "CREATE TABLE IF NOT EXISTS samples(session INTEGER,"
            + ",".join(col + " REAL" for col in COLS)
            + ",PRIMARY KEY(session,ms))"
        )
        key = db.execute(
            "INSERT INTO sessions(created,source) VALUES(?,?)", (time.time(), source)
        ).lastrowid
        db.executemany(
            "INSERT INTO samples VALUES ("
            + ",".join("?" for _ in range(len(COLS) + 1))
            + ")",
            ((key, *row) for row in zip(*(data[k] for k in COLS))),
        )
    return key


def restore(path, key):
    if not Path(path).is_file():
        raise ValueError("No database found")
    with sqlite3.connect(path) as db:
        rows = db.execute(
            "SELECT " + ",".join(COLS) + " FROM samples WHERE session=? ORDER BY ms",
            (key,),
        ).fetchall()
    return validate(np.asarray(rows, dtype=float))
