"""Read-only acquisition for the standalone encoder recorder, never a drive ECU."""

import binascii
import csv
import hashlib
import json
import math
import re
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import serial

from .data import ROOT
from .life import COLUMNS
from .serialio import query

HEADER = b"ms,seq,rpm,temp_c,ax_mg,ay_mg,az_mg,bus_v,bus_a,flags"
IDENTITY = "ID recorder-v1"


def check_meta(meta):
    required = {"origin", "mode", "asset", "seconds", "hours"}
    if not isinstance(meta, dict) or not required.issubset(meta):
        raise ValueError("Incomplete capture metadata")
    if (
        not isinstance(meta["asset"], str)
        or type(meta["seconds"]) is not int
        or meta["origin"] not in ("serial", "synthetic")
        or meta["mode"] not in ("idle", "rotation")
        or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,63}", meta["asset"])
        or not 3 <= meta["seconds"] <= 600
    ):
        raise ValueError(
            "Invalid capture metadata. Use a short asset ID and 3 to 600 seconds."
        )
    hours = meta["hours"]
    if hours is not None and (
        type(hours) not in (int, float) or not math.isfinite(hours) or hours < 0
    ):
        raise ValueError("Supply actual nonnegative operating hours")


def decode(raw):
    payload, sep, code = raw.rstrip(b"\r\n").rpartition(b",")
    if (
        not raw.endswith(b"\n")
        or not sep
        or code != b"%04X" % binascii.crc_hqx(payload, 0xFFFF)
    ):
        raise ValueError("Incomplete recorder line or CRC mismatch")
    fields = payload.split(b",")
    if len(fields) != 10 or not all(fields[i].isdigit() for i in (0, 1, 9)):
        raise ValueError("Invalid recorder row")
    row = list(map(float, fields))
    if row[9] != 0:
        raise ValueError(
            f"Recorder flagged sample {fields[1].decode()} with mask {fields[9].decode()}"
        )
    if not all(
        lo <= v <= hi
        for v, lo, hi in zip(
            row,
            [0, 0, 0, -20, -2000, -2000, -2000, 0, -0.005, 0],
            [2**32 - 1, 2**32 - 1, 900, 125, 2000, 2000, 2000, 6.3, 0.36, 0],
            strict=True,
        )
    ):
        raise ValueError("Reading outside the recorder profile")
    return payload, row


def inspect(raw, meta):
    check_meta(meta)
    table = bytearray(HEADER + b"\n")
    rows = []
    for line in raw.splitlines(keepends=True):
        payload, row = decode(line)
        rows.append(row)
        table.extend(payload + b"\n")
    if abs(len(rows) - 100 * meta["seconds"]) > 2:
        raise ValueError("Unexpected sample count")
    a = np.asarray(rows)
    gaps = np.diff(a[:, 0])
    if (np.diff(a[:, 1]) != 1).any():
        raise ValueError("Sequence discontinuity")
    if (
        np.any(gaps <= 0)
        or np.max(gaps) > 20
        or np.mean((gaps >= 6) & (gaps <= 14)) < 0.98
        or abs(gaps.sum() - (len(a) - 1) * 10) > 30
    ):
        raise ValueError("Recorder timing failed")
    speed, temp, volts, amps = a[:, 2], a[:, 3], a[:, 7], a[:, 8]
    accel = a[:, 4:7]
    gravity = float(np.linalg.norm(accel.mean(axis=0)))
    if not 800 <= gravity <= 1200:
        raise ValueError("Check the accelerometer scale and mounting")
    if meta["mode"] == "idle":
        if speed.max() > 0 or volts.max() > 0.1 or np.abs(amps).max() > 0.005:
            raise ValueError("Idle requires a stationary, isolated motor")
    elif speed.min() < 30 or volts.min() < 0.5 or amps.mean() <= 0.005:
        raise ValueError("Rotation requires sustained encoder pulses and motor power")
    metrics = dict(
        samples=len(a),
        elapsed_s=gaps.sum() / 1000,
        median_rpm=np.median(speed),
        temp_c=temp.mean(),
        bus_v=volts.mean(),
        bus_a=amps.mean(),
        mean_power_w=(volts * amps).mean(),
        vibration_mg=np.linalg.norm(accel.std(axis=0)),
        gravity_mg=gravity,
        p99_gap_ms=np.percentile(gaps, 99),
    )
    return bytes(table), {
        k: round(float(v), 6) if k != "samples" else v for k, v in metrics.items()
    }


def digest(data):
    return hashlib.sha256(data).hexdigest()


def record(folder, meta, stream):
    check_meta(meta)
    folder.mkdir(parents=True, exist_ok=False)
    data = folder / "raw.log"
    manifest = folder / "session.json"
    meta = {
        **meta,
        "captured_utc": datetime.now(timezone.utc).isoformat(),
        "profile": "recorder-v1",
    }
    try:
        with data.open("xb") as f:
            for line in stream:
                f.write(line)
        raw = data.read_bytes()
        table, metrics = inspect(raw, meta)
        (folder / "samples.csv").write_bytes(table)
        report = dict(
            accepted=True,
            meta=meta,
            metrics=metrics,
            meta_sha256=digest(json.dumps(meta, sort_keys=True).encode()),
            raw_sha256=digest(raw),
            csv_sha256=digest(table),
        )
    except (ValueError, RuntimeError, OSError) as exc:
        manifest.write_text(
            json.dumps(dict(accepted=False, meta=meta, error=str(exc)), indent=2) + "\n"
        )
        raise
    manifest.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    return report


def audit(folder):
    report = json.loads((folder / "session.json").read_text())
    if report.get("accepted") is not True or report["meta"]["profile"] != "recorder-v1":
        raise ValueError("Rejected or unknown capture")
    raw = (folder / "raw.log").read_bytes()
    table, metrics = inspect(raw, report["meta"])
    if (
        digest(raw) != report["raw_sha256"]
        or digest(json.dumps(report["meta"], sort_keys=True).encode())
        != report["meta_sha256"]
        or digest(table) != report["csv_sha256"]
        or table != (folder / "samples.csv").read_bytes()
        or metrics != report["metrics"]
    ):
        raise ValueError("Session contents changed")
    return report


def serial_rows(device, seconds):
    with serial.Serial(device, 230400, timeout=0.12, write_timeout=1) as port:
        time.sleep(2)
        if query(port, "ID ", b"?") != IDENTITY:
            raise ValueError("Wrong recorder identity")
        end = time.monotonic() + seconds + 2
        for _ in range(seconds * 100):
            line = port.readline(192)
            if not line or time.monotonic() > end:
                raise RuntimeError("Recorder timeout")
            yield line


def series(folders, out):
    runs = [audit(path) for path in folders]
    records = []
    assets = set()
    signatures = set()
    for run in runs:
        m = run["meta"]
        if m["origin"] != "serial" or m["mode"] != "rotation" or m["hours"] is None:
            raise ValueError(
                "Require rotation recordings from serial with known operating hours"
            )
        assets.add(m["asset"])
        signatures.add(run["raw_sha256"])
        stats = run["metrics"]
        records.append(
            (
                m["asset"],
                m["hours"],
                stats["vibration_mg"],
                stats["temp_c"],
                stats["bus_a"],
                0,
            )
        )
    if (
        len(records) < 6
        or len(assets) != 1
        or len({r[1] for r in records}) != len(records)
        or len(signatures) != len(records)
    ):
        raise ValueError(
            "Need at least six distinct sessions and hour readings for one asset"
        )
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["asset", *COLUMNS])
        writer.writerows(sorted(records))
    return {
        "asset": records[0][0],
        "observations": len(records),
        "active_history": str(out),
    }


def add(subs):
    root = subs.add_parser("bench", help="Standalone 6 V recorder")
    root.set_defaults(handler=run)
    ops = root.add_subparsers(dest="action", required=True)
    for op in ("demo", "capture", "audit", "series"):
        p = ops.add_parser(op)
        if op == "audit":
            p.add_argument("folder", type=Path)
        else:
            p.add_argument("--out", type=Path, required=True)
        if op == "series":
            p.add_argument("folders", nargs="+", type=Path)
        if op == "capture":
            p.add_argument("--device", required=True)
            p.add_argument("--asset", required=True)
            p.add_argument("--hours", type=float)
            p.add_argument("--mode", choices=("idle", "rotation"), required=True)
            p.add_argument("--seconds", type=int, default=30)


def run(a):
    if a.action == "audit":
        result = audit(a.folder)
    elif a.action == "series":
        result = series(a.folders, a.out)
    elif a.action == "demo":
        raw = subprocess.check_output([str(ROOT / "build/recorder_test"), "fixture"])
        result = record(
            a.out,
            dict(
                origin="synthetic",
                mode="rotation",
                seconds=3,
                hours=None,
                asset="fixture",
            ),
            raw.splitlines(keepends=True),
        )
    else:
        meta = dict(
            origin="serial",
            mode=a.mode,
            asset=a.asset,
            hours=a.hours,
            seconds=a.seconds,
        )
        result = record(a.out, meta, serial_rows(a.device, a.seconds))
    print(json.dumps(result, indent=2, allow_nan=False))
