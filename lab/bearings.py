"""External XJTU-SY experiment. No redistribution of the raw vibration records."""

import hashlib
import sys
from concurrent.futures import ProcessPoolExecutor
from zipfile import ZipFile

import numpy as np

from .life import fit_forest, trends

SHA256 = "37511aad1ade95d05d5d8d33d68a75349f8b2452a92f81fce3d7d0c4f89185fd"
CONDITIONS = ("35Hz12kN", "37.5Hz11kN", "40Hz10kN")
LENGTHS = (
    (123, 161, 158, 122, 52),
    (491, 161, 533, 42, 339),
    (2538, 2496, 371, 1515, 114),
)


def snapshot(wave):
    if wave.shape != (32768, 2) or not np.isfinite(wave).all():
        raise ValueError("Expected two finite 1.28 second channels at 25.6 kHz")
    ac = wave - wave.mean(axis=0)
    power = ac**2
    rms = np.sqrt(power.mean(axis=0))
    if np.any(rms <= 0):
        raise ValueError("Constant accelerometer channel")
    return np.concatenate(
        [rms, np.max(abs(ac), axis=0) / rms, np.mean(power**2, axis=0) / rms**4]
    )


def _batch(item):
    path, folder, start, end = item
    rows = []
    with ZipFile(path) as z:
        for i in range(start, end):
            member = f"XJTU_SY/XJTU-SY_Bearing_Datasets/{folder}/{i}.csv"
            with z.open(member) as f:
                if (
                    f.readline().strip()
                    != b"Horizontal_vibration_signals,Vertical_vibration_signals"
                ):
                    raise ValueError("Unexpected channel names")
                rows.append(snapshot(np.loadtxt(f, delimiter=",")))
    return folder.split("/")[1], rows


def extract(path):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != SHA256:
            raise ValueError(
                "Expected the pinned XJTU-SY archive, see docs/validation.md"
            )
    batches = []
    for c, counts in enumerate(LENGTHS, 1):
        for n, count in enumerate(counts, 1):
            folder = f"{CONDITIONS[c - 1]}/Bearing{c}_{n}"
            for start in range(1, count + 1, 100):
                batches.append((path, folder, start, min(start + 100, count + 1)))
    units = {}
    with ProcessPoolExecutor(max_workers=4) as pool:
        for i, (name, rows) in enumerate(pool.map(_batch, batches), 1):
            units.setdefault(name, []).extend(rows)
            if i % 10 == 0:
                print(f"{i}/{len(batches)} batches", file=sys.stderr, flush=True)
    return {k: np.asarray(v) for k, v in units.items()}


def compare(units):
    x, y = {}, {}
    for name, signals in units.items():
        t = np.arange(len(signals)) / 60.0
        c = int(name[7]) - 1
        x[name] = np.column_stack(
            [trends(t[:-1], signals[:-1]), np.full(len(t) - 6, 35 + 2.5 * c)]
        )
        y[name] = t[-1] - t[5:-1]
    folds = []
    for name in sorted(units):
        train = sorted(set(units) - {name})
        pred = fit_forest(x, y, train).predict(x[name]) * 60
        matched = [len(units[k]) - 1 for k in train if k[:8] == name[:8]]
        baseline = np.maximum(0, np.median(matched) - 60 * x[name][:, 0])
        truth = y[name] * 60
        a = units[name]
        idx = np.unique(np.linspace(0, len(a) - 1, min(100, len(a)), dtype=int))
        folds.append(
            dict(
                bearing=name,
                condition=CONDITIONS[int(name[7]) - 1],
                snapshots=len(a),
                mae_minutes=round(float(np.mean(abs(pred - truth))), 3),
                baseline_minutes=round(float(np.mean(abs(baseline - truth))), 3),
                rms_trace=[[int(i), *a[i, :2].round(5).tolist()] for i in idx],
            )
        )

    def avg(key):
        return round(float(np.mean([v[key] for v in folds])), 2)

    return dict(
        source="XJTU-SY, two-axis accelerometer data",
        archive_sha256=SHA256,
        target="Minutes to last recording, full bearing held out. Descriptive point estimates only.",
        trace_columns=["elapsed_min", "horizontal_rms", "vertical_rms"],
        assets=len(units),
        snapshots=sum(map(len, units.values())),
        asset_mean_mae_minutes=avg("mae_minutes"),
        matched_median_mae_minutes=avg("baseline_minutes"),
        folds=folds,
    )
