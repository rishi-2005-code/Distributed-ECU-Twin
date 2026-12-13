"""Review dry HIL and independent bench data. No automatic commissioning verdict."""

import csv
import json
import math
import time
from pathlib import Path

from . import bench, line

CHANNELS = ("median_rpm", "temp_c", "bus_v", "bus_a", "vibration_mg")


def check_receipt(path):
    r = json.loads(path.read_text())
    if (
        not isinstance(r, dict)
        or r.get("source") != "serial HIL"
        or r.get("firmware") != "process-hil-v1"
    ):
        raise ValueError("Expected a line_hil serial receipt")
    args = r.get("scenario")
    t = r.get("completed_utc")
    if (
        not isinstance(args, dict)
        or set(args) != {"mask", "start", "duration", "inflow", "policy"}
        or type(t) is not int
        or not 0 < t <= time.time() + 5
    ):
        raise ValueError("Invalid scenario or completion time")
    actual = line.transcript(line.rows(**args), r.get("nodes"))
    if any(r.get(k) != v for k, v in actual.items()):
        raise ValueError("Receipt differs from the current decision model")
    return r


def references(path):
    if path is None:
        return {}
    values = {}
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != ["raw_sha256", *CHANNELS]:
            raise ValueError("Expected raw_sha256," + ",".join(CHANNELS))
        for row in reader:
            key = row["raw_sha256"]
            if key in values or None in row or not all(row.values()):
                raise ValueError("Supply one complete reference per capture")
            values[key] = {k: float(row[k]) for k in CHANNELS}
            if not all(map(math.isfinite, values[key].values())):
                raise ValueError("Non-finite reference")
    return values


def review(folders, receipt=None, reference=None):
    hil = check_receipt(receipt) if receipt else None
    by_digest = references(reference)
    observations = []
    seen = set()
    asset = None
    modes = set()
    for folder in folders:
        capture = bench.audit(folder)
        meta = capture["meta"]
        key = capture["raw_sha256"]
        if meta["origin"] != "serial":
            raise ValueError("Synthetic captures cannot enter the bench review")
        if key in seen or asset not in (None, meta["asset"]):
            raise ValueError("Use distinct sessions from one bench asset")
        seen.add(key)
        asset = meta["asset"]
        modes.add(meta["mode"])
        ref = by_digest.pop(key, None)
        metrics = capture["metrics"]
        observations.append(
            dict(
                mode=meta["mode"],
                captured_utc=meta["captured_utc"],
                raw_sha256=key,
                metrics=metrics,
                reference=ref,
                measured_minus_reference={
                    k: round(metrics[k] - ref[k], 6) for k in CHANNELS
                }
                if ref
                else None,
            )
        )
    if by_digest:
        raise ValueError("Reference does not match a supplied capture")
    pending = []
    if not hil:
        pending.append("Line ECU serial replay")
    elif hil["nodes"] == 1:
        pending.append("Four-board distributed replay")
    for mode in ("idle", "rotation"):
        if mode not in modes:
            pending.append(f"Bench {mode} capture")
    if not observations or any(not x["reference"] for x in observations):
        pending.append("Independent instrument comparison")
    return dict(
        scope="Evidence inventory only. Review provenance, instrument uncertainty and deviations independently.",
        asset=asset,
        serial_replay=hil,
        bench=observations,
        missing=pending,
        commissioning="Requires separate site assessment",
    )


def add(subs):
    p = subs.add_parser(
        "plant-review",
        help="Compare serial logs, a dry HIL receipt and optional reference measurements",
    )
    p.add_argument("folders", nargs="*", type=Path)
    p.add_argument("--receipt", type=Path)
    p.add_argument("--reference", type=Path)
    p.set_defaults(handler=run)


def run(a):
    try:
        result = review(a.folders, a.receipt, a.reference)
    except (KeyError, TypeError, IndexError) as e:
        raise ValueError("Incomplete or malformed evidence") from e
    print(json.dumps(result, indent=2, allow_nan=False))
