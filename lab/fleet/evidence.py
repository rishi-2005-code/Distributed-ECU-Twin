"""Offline inspection files. Only derived measurements and digests enter a passport."""

import hashlib
import json
import time
from pathlib import Path

import numpy as np
from scipy import ndimage, signal
from scipy.io import wavfile

from ..current_net import features, infer
from ..rotating import read_burst

KINDS = ("thermal", "visual", "sound", "current", "vibration")


def region(mask):
    labels, n = ndimage.label(mask)
    if not n:
        return dict(pixels=0, box=None)
    counts = np.bincount(labels.ravel())[1:]
    best = int(np.argmax(counts))
    y, x = ndimage.find_objects(labels)[best]
    return dict(pixels=int(counts[best]), box=[x.start, y.start, x.stop, y.stop])


def thermal(grid):
    if (
        grid.ndim != 2
        or min(grid.shape) < 8
        or not np.isfinite(grid).all()
        or grid.min() < -100
        or grid.max() > 1500
    ):
        raise ValueError("Supply a radiometric temperature grid in degrees Celsius")
    median = float(np.median(grid))
    hot = region(grid >= median + 15)
    return dict(
        label="Thermal hot spot",
        review=hot["pixels"] >= 4,
        peak_c=float(grid.max()),
        median_c=round(median, 3),
        rise_c=round(float(grid.max() - median), 3),
        **hot,
    )


def visual(frame, reference):
    if frame.shape != reference.shape or frame.ndim != 3 or min(frame.shape[:2]) < 24:
        raise ValueError("Use aligned reference and inspection frames of equal size")
    d = frame.astype(float) - reference.astype(float)
    d -= np.median(d, axis=(0, 1))
    area = region(ndimage.binary_opening(np.abs(d).max(2) > 45, iterations=2))
    return dict(
        label="Visible change",
        review=area["pixels"] >= max(18, 0.005 * frame.shape[0] * frame.shape[1]),
        **area,
    )


def audio(data, rate, ref, other):
    if rate != other or not 8000 <= rate <= 192000:
        raise ValueError("Use a common 8–192 kHz sampling rate")

    def spectrum(x):
        if x.ndim != 1 or len(x) < rate or not np.isfinite(x).all():
            raise ValueError("Supply at least a second of mono WAV")
        x = x.astype(float)
        x -= x.mean()
        if np.std(x) <= 1e-8:
            raise ValueError("Silent recording")
        f, p = signal.welch(x, rate, nperseg=rate // 2)
        return f, p / max(np.sum(p), 1e-20)

    f, p = spectrum(data)
    _, q = spectrum(ref)
    ratio = 10 * np.log10((p + 1e-8) / (q + 1e-8))
    valid = (f > 30) & (p > 0.003)
    k = int(np.argmax(np.where(valid, ratio, -np.inf)))
    return dict(
        label="New acoustic tone",
        review=bool(valid.any() and ratio[k] > 12),
        tone_hz=float(f[k]) if valid.any() else None,
        change_db=round(float(ratio[k]), 2) if valid.any() else None,
    )


def classify(kind, path, reference=None, hz=50, poles=4):
    for f in (path, reference):
        if f and Path(f).stat().st_size > 64 * 1024**2:
            raise ValueError("Inspection file limit is 64 MiB")
    if kind in ("visual", "sound") and not reference:
        raise ValueError("Supply a matching healthy reference")
    if kind == "thermal":
        return thermal(np.loadtxt(path, delimiter=","))
    if kind == "visual":
        from PIL import Image

        def image(f):
            with Image.open(f) as im:
                if im.width * im.height > 4000000:
                    raise ValueError("Use up to four megapixels")
                return np.asarray(im.convert("RGB"))

        return visual(image(path), image(reference))
    if kind == "sound":
        rate, x = wavfile.read(path)
        other, y = wavfile.read(reference)
        return audio(x, rate, y, other)
    if kind != "current":
        raise ValueError("Unknown modality")
    d = read_burst(path)
    dt = np.diff(d["s"])
    if (
        not len(dt)
        or dt.min() <= 0
        or np.ptp(dt) > 0.015 * dt.mean()
        or np.ptp(d["rpm"]) > 0.01 * d["rpm"].mean()
    ):
        raise ValueError("Need steady speed and uniform samples")
    z = infer(
        features(
            [d[k] for k in ("ia", "ib", "ic")],
            1 / dt.mean(),
            hz,
            d["rpm"].mean(),
            poles,
        )
    )
    return dict(review=z["index"] != 0, **z)


def replay(features, port):
    import serial

    with serial.Serial(port, 230400, timeout=0.6, write_timeout=1) as link:
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            link.write(b"ID\n")
            if link.readline(128).strip() == b"ID process-hil-v1":
                break
        else:
            raise ValueError("Expected isolated line_hil firmware")
        time.sleep(0.15)
        link.reset_input_buffer()
        link.write(("M " + " ".join(map(str, features["features"])) + "\n").encode())
        expected = ["N", str(features["index"]), *map(str, features["logits"])]
        if link.readline(128).decode().split() != expected:
            raise ValueError("Embedded inference mismatch or timeout")
    return True


def record(s, key, stamp, kind, result, digest, reference=None):
    if kind not in KINDS or type(stamp) is not int or not 0 < stamp <= time.time() + 5:
        raise ValueError("Supply a UTC acquisition time in seconds and valid modality")
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        s.asset(key)
        previous = s.one(
            "SELECT MAX(t) t FROM evidence WHERE asset=? AND kind=?", (key, kind)
        )["t"]
        if previous and stamp <= previous:
            raise ValueError("Evidence must be ordered")
        s.sql(
            "INSERT INTO evidence VALUES(?,?,?,?,?,?)",
            (key, stamp, kind, digest, reference, json.dumps(result, allow_nan=False)),
        )
        if result["review"]:
            s.open_job(
                key,
                dict(
                    created=stamp,
                    source="evidence",
                    kind=kind,
                    state="Inspect",
                    part="INSPECTION",
                    note="M03",
                    cause=result["label"],
                    before={},
                    history=[],
                    reference=reference,
                ),
            )
        s.log(
            "inspector",
            "evidence",
            key,
            dict(kind=kind, digest=digest, review=result["review"]),
        )
    return result


def operate(a, s):
    result = classify(a.kind, a.path, a.reference, a.mains, a.poles)
    if a.device:
        if a.kind != "current":
            raise ValueError("Edge replay supports current features")
        result["serial_match"] = replay(result, a.device)
    if a.record:

        def digest(p):
            return hashlib.sha256(p.read_bytes()).hexdigest() if p else None

        record(s, a.asset, a.end, a.kind, result, digest(a.path), digest(a.reference))
    return result
