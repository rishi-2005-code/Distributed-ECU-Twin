"""Slip-aware motor current signature features and fixed-point neural inference."""

import json
from functools import lru_cache

import numpy as np

from .data import ROOT

LABELS = (
    "Nominal spectrum",
    "Rotor sidebands",
    "Phase imbalance",
    "Harmonic distortion",
)


def features(currents, fs, hz, rpm, poles=4):
    x = np.asarray(currents, dtype=float)
    if (
        x.ndim != 2
        or x.shape[0] != 3
        or hz not in (50, 60)
        or not np.isfinite(x).all()
        or fs < 1000
        or x.shape[1] < 1.99 * fs
        or not np.isfinite(rpm)
        or poles < 2
        or poles % 2
    ):
        raise ValueError(
            "Need three synchronized current channels, >=2 seconds, >=1 kHz"
        )
    slip = 1 - rpm * poles / (120 * hz)
    delta = 2 * slip * hz
    if not 0.008 <= slip <= 0.18 or delta <= 3 * fs / x.shape[1]:
        raise ValueError("Outside supported slip or frequency resolution")
    x = x - x.mean(1, keepdims=True)
    mag = np.abs(np.fft.rfft(x * np.hanning(x.shape[1]), axis=1))
    f = np.fft.rfftfreq(x.shape[1], 1 / fs)

    def peak(freq):
        return mag[:, abs(f - freq) <= max(0.5, fs / x.shape[1])].max(axis=1)

    main = peak(hz)
    if main.min() < 1e-5 * x.shape[1]:
        raise ValueError("Current fundamental absent")
    lower, upper = peak(hz - delta) / main, peak(hz + delta) / main
    third, fifth, seventh = (peak(h * hz) / main for h in (3, 5, 7))
    rms = np.sqrt((x * x).mean(1))
    return np.clip(
        [
            lower.mean() / 0.14,
            upper.mean() / 0.14,
            np.minimum(lower, upper).min() / 0.14,
            np.ptp(main) / main.mean() / 0.5,
            np.ptp(rms) / rms.mean() / 0.5,
            third.mean() / 0.2,
            fifth.mean() / 0.2,
            seventh.mean() / 0.2,
        ],
        0,
        1,
    )


@lru_cache(maxsize=1)
def weights():
    return json.loads((ROOT / "firmware/mcsa.json").read_text())


def infer(vector, model=None):
    z = np.rint(np.asarray(vector) * 127).astype(np.int64)
    feature_bytes = z.tolist()
    for layer in model or weights():
        z = z @ np.array(layer["weights"]) + layer["bias"]
        if layer["divisor"]:
            z = np.clip(z // layer["divisor"], 0, 127)
    idx = int(z.argmax())
    return dict(
        index=idx,
        label=LABELS[idx],
        features=feature_bytes,
        margin=int(z[idx] - np.sort(z)[-2]),
        logits=z.tolist(),
    )


def study(seed, label):
    rng = np.random.default_rng(seed)
    hz = rng.choice([50, 60])
    slip = rng.uniform(0.023, 0.11)
    t = np.arange(4096) / 2048
    a = 2 * np.pi * hz * t
    phases = (
        a[None, :]
        + np.array([0, 2 * np.pi / 3, -2 * np.pi / 3])[:, None]
        + rng.uniform(0, 6.28)
    )
    imbalance = rng.uniform(0.08, 0.4) if label == 2 else rng.uniform(0, 0.05)
    amplitude = rng.uniform(0.3, 10) * np.ones(3)
    amplitude[rng.integers(3)] *= 1 - imbalance
    rotor = rng.uniform(0.06, 0.25) if label == 1 else rng.uniform(0, 0.04)
    v = (1 + rotor * np.cos(2 * slip * a)) * np.sin(phases)
    for h in [3, 5, 7]:
        v += (
            rng.uniform(0.025, 0.16) if label == 3 else rng.uniform(0, 0.03)
        ) * np.sin(h * phases)
    currents = amplitude[:, None] * (v + rng.normal(0, 0.025, v.shape))
    return features(currents, 2048, hz, 30 * hz * (1 - slip))
