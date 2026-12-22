"""Calibrated vibration capture and held-out life audits for the engineering host."""

import csv
import hashlib
import math
import wave
from collections import defaultdict

import numpy as np
from scipy import signal

from ..fleet.analysis import number
from ..fleet.store import code


def acquire(path, device, rate, seconds):
    """Explicitly selected mono DAQ input only. Refuse buffer overflows."""
    import sounddevice as sd

    if not 12000 <= rate <= 192000 or not 1 <= seconds <= 60 or device < 0:
        raise ValueError("Choose an input device, 12–192 kHz and 1–60 seconds")
    with sd.RawInputStream(
        device=device, samplerate=rate, channels=1, dtype="int16"
    ) as stream:
        if stream.samplerate != rate:
            raise ValueError("Unexpected DAQ rate")
        samples = bytearray()
        for _ in range(seconds):
            block, over = stream.read(rate)
            if over or len(block) != 2 * rate:
                raise ValueError("DAQ overflow or incomplete capture")
            samples.extend(block)
    with path.open("xb") as f, wave.open(f, "wb") as out:
        out.setparams((1, 2, rate, 0, "NONE", ""))
        out.writeframes(samples)


def spectrum(path, mg_per_count):
    scale = number(mg_per_count, 1e-9, 1e4)
    if path.stat().st_size > 24 * 1024**2:
        raise ValueError("Oversized DAQ file")
    with wave.open(str(path)) as f:
        rate = f.getframerate()
        n = f.getnframes()
        if not (
            f.getnchannels() == 1
            and f.getsampwidth() == 2
            and 12000 <= rate <= 192000
            and rate <= n <= 60 * rate
        ):
            raise ValueError("Use 1–60 seconds of 12–192 kHz mono 16-bit PCM")
        raw = np.frombuffer(f.readframes(n), dtype="<i2").astype(float)
    if len(raw) != n or abs(raw).max() >= 32767 or raw.std() < 1:
        raise ValueError("Truncated, clipped or flat waveform")
    ac = (raw - raw.mean()) * scale
    band = signal.sosfiltfilt(
        signal.butter(
            4, [1000, min(10000, rate * 0.42)], "bandpass", fs=rate, output="sos"
        ),
        ac,
    )
    env = abs(signal.hilbert(band))

    def peak(x):
        hz, p = signal.welch(x, fs=rate, nperseg=rate)
        k = 5 + np.argmax(p[5:])
        return int(hz[k]) if p[k] > 1e-8 and p[k] > 10 * np.median(p[5:]) else None

    return dict(
        rate_hz=rate,
        samples=n,
        mg_per_count=scale,
        rms_mg=round(float(ac.std()), 6),
        peak_hz=peak(ac),
        envelope_hz=peak(env),
        band_rms_mg=round(float(band.std()), 6),
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
    )


def vibration(path, reference, scale, threshold_db=6):
    actual, base = (spectrum(f, scale) for f in (path, reference))
    if (
        actual["rate_hz"] != base["rate_hz"]
        or not base["band_rms_mg"]
        or actual["sha256"] == base["sha256"]
    ):
        raise ValueError(
            "Supply independent recordings with the same rate and measurable reference band"
        )
    delta = 20 * math.log10(max(actual["band_rms_mg"], 1e-9) / base["band_rms_mg"])
    alert = delta >= number(threshold_db, 0.1, 80)
    return dict(
        **actual,
        reference=base["sha256"],
        change_db=round(delta, 3),
        threshold_db=threshold_db,
        review=alert,
        label="High-frequency vibration rise"
        if alert
        else "Vibration within comparison limit",
    )


def calibrate(path, coverage=0.9):
    """Split conformal intervals on whole assets, never splitting windows across cohorts."""
    groups = defaultdict(dict)
    ids = {}
    number(coverage, 0.5, 0.999)
    with path.open(newline="") as stream:
        for row in csv.DictReader(stream):
            uid = code(row["asset"])
            cohort = code(row["family"])
            part = row["partition"]
            if part not in ("calibration", "test"):
                raise ValueError("Use calibration or test partitions")
            age, pred, fail = [
                number(float(row[k])) for k in ("hours", "forecast_h", "failure_h")
            ]
            if fail <= age or ids.setdefault(uid, (cohort, part, fail)) != (
                cohort,
                part,
                fail,
            ):
                raise ValueError("Keep complete, independent, pre-failure histories")
            seq = groups[cohort].setdefault(uid, [])
            if seq and seq[-1][0] >= age:
                raise ValueError("Expected increasing operating hours")
            seq.append((age, pred, fail - age))
    if not ids:
        raise ValueError("No histories")
    result = []
    for family, machines in groups.items():
        scores = sorted(
            max(abs(p - y) for _, p, y in seq)
            for uid, seq in machines.items()
            if ids[uid][1] == "calibration"
        )
        hold = [seq for uid, seq in machines.items() if ids[uid][1] == "test"]
        k = math.ceil((len(scores) + 1) * coverage)
        if k > len(scores) or not hold:
            raise ValueError("Insufficient calibration or test assets in " + family)
        radius = scores[k - 1]
        hits = sum(all(abs(p - y) <= radius for _, p, y in seq) for seq in hold)

        def mean(fn, hold=hold):
            return round(
                float(
                    np.mean([np.mean([fn(p, y) for _, p, y in seq]) for seq in hold])
                ),
                4,
            )

        result.append(
            dict(
                family=family,
                calibration=len(scores),
                test=len(hold),
                covered=hits,
                coverage=hits / len(hold),
                radius_h=radius,
                mae_h=mean(lambda p, y: abs(p - y)),
                width_h=mean(
                    lambda p, y, radius=radius: p + radius - max(0, p - radius)
                ),
            )
        )
    return dict(
        target=coverage,
        cohorts=result,
        input_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        scope="Completed failures only. Use independent predictions from a frozen model. Check selection bias and operating regime before reuse.",
    )
