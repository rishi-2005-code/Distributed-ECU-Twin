"""A reduced-order observer independent of the C++ RK4 rig."""

from dataclasses import dataclass

import numpy as np


@dataclass(frozen=True)
class Motor:
    resistance: float = 1.4
    friction: float = 0.00012

    def __post_init__(self):
        if not (0.5 <= self.resistance <= 3 and 0.00002 <= self.friction <= 0.00035):
            raise ValueError("Parameters outside supported motor range")


def calibrate(d):
    """Steady-state electrical and mechanical balances, using healthy data only."""
    w = d["rpm"] * np.pi / 30
    drive = np.roll(d["duty"], 1)
    i = d["bus_a"] / np.maximum(drive, 0.05)
    ok = (d["valid"] == 1) & (d["state"] == 1) & (drive > 0.35) & (i > 0.4) & (w > 100)
    ok &= (abs(d["rpm"] - d["target_rpm"]) < 10) & (d["target_rpm"] >= 1000)
    ok &= np.convolve(ok.astype(int), np.ones(30, dtype=int), "full")[: len(ok)] == 30
    if ok.sum() < 200:
        raise ValueError("Need at least 2 seconds of settled, healthy rotation")
    r = (drive * d["bus_v"] - 0.032 * w) / np.maximum(i, 0.05)
    b = 0.032 * i / np.maximum(w, 1) - 0.026**2 / (1 + d["load_ohm"])
    return Motor(float(np.median(r[ok])), float(np.median(b[ok])))


def observe(d, motor=Motor()):
    """Two backward Euler steps per 10 ms with weak speed and thermal correction.

    Predict k from k-1 commands. Correct the observer only after saving the prediction.
    Reset on a missing pair rather than inventing measurements across gaps.
    """
    n = len(d["ms"])
    rpm = np.full(n, np.nan)
    amps = rpm.copy()
    temp = rpm.copy()
    seq = d["seq"]
    valid = d["valid"]
    ms = d["ms"]
    speed = d["rpm"]
    temperature = d["temp_c"]
    duty = d["duty"]
    voltage = d["bus_v"]
    load = d["load_ohm"]
    fan = d["fan"]
    i = w = 0.0
    t = ambient = 25.0
    fan_frac = 0.0
    for k in range(n):
        if not valid[k]:
            continue
        j = k - 1
        if (
            k == 0
            or not valid[j]
            or (seq[k] - seq[j]) % 256 != 1
            or not 4 <= ms[k] - ms[j] <= 16
        ):
            w = speed[k] * np.pi / 30
            i = d["bus_a"][k] / max(0.1, duty[k])
            t = temperature[k]
            if k == 0:
                ambient = min(35.0, max(15.0, t))
            fan_frac = fan[k]
            continue
        h = (ms[k] - ms[j]) / 2000
        a = 1 + h * motor.resistance / 0.010
        b = h * 0.032 / 0.010
        c = h * 0.032 / 0.00024
        e = 1 + h * (motor.friction + 0.026**2 / (1 + load[j])) / 0.00024
        fan_frac += 0.06 * (fan[j] - fan_frac)
        for _ in range(2):
            rhs = i + h * duty[j] * voltage[j] / 0.010
            i = max(0.0, (e * rhs - b * w) / (a * e + b * c))
            w = (w + c * i) / e
            q = motor.resistance * i * i + 0.35 * motor.friction * w * w
            t += h * (q - (0.17 + 0.65 * fan_frac) * (t - ambient)) / 8
        rpm[k] = w * 30 / np.pi
        amps[k] = duty[j] * i
        temp[k] = t
        w += 0.01 * (speed[k] * np.pi / 30 - w)
        t += 0.001 * (temperature[k] - t)
    return {"rpm": rpm, "bus_a": amps, "temp_c": temp}


def spectrum(accel, dt=0.01):
    a = accel - np.mean(accel)
    win = np.hanning(len(a))
    return np.fft.rfftfreq(len(a), dt), 2 * np.abs(np.fft.rfft(win * a)) / np.sum(win)


RAW = [
    "rpm",
    "bus_a",
    "temp_c",
    "duty",
    "supply",
    "load",
    "rms_mg",
    "crest",
    "kurtosis",
    "peak_mg",
    "order_1x",
    "slope_c",
]
DELTA = ["rpm_error", "amp_error", "thermal_error", "rpm_rmse", "amp_rmse", "temp_rmse"]


def windows(d, twin):
    """One-second causal windows with a 0.5 s hop. Reject bad or interrupted data."""
    ends = []
    features = []
    for end in range(100, len(d["ms"]) + 1, 50):
        sl = slice(end - 100, end)
        if not np.all(d["state"][sl] == 1) or not np.isfinite(twin["rpm"][sl]).all():
            continue
        dt = np.diff(d["ms"][sl]).mean() / 1000
        if not 0.009 <= dt <= 0.011:
            continue
        mean = [
            d[k][sl].mean()
            for k in ["rpm", "bus_a", "temp_c", "duty", "bus_v", "load_ohm"]
        ]
        if mean[0] < 800 or np.ptp(d["target_rpm"][sl]) > 20:
            continue
        a = d["accel_mg"][sl]
        z = a - a.mean()
        rms = max(1e-6, np.sqrt(np.mean(z * z)))
        freq, mag = spectrum(a, dt)
        peak = mag[np.abs(freq - mean[0] / 60) <= 2]
        vib = [
            rms,
            max(abs(z)) / rms,
            np.mean((z / rms) ** 4),
            mag.max(),
            max(peak, default=0),
            (
                d["temp_c"][end - 10 : end].mean()
                - d["temp_c"][end - 100 : end - 90].mean()
            )
            / (90 * dt),
        ]
        diff = np.array([d[k][sl] - twin[k][sl] for k in ("rpm", "bus_a", "temp_c")])
        features.append(
            [*mean, *vib, *diff.mean(axis=1), *np.sqrt((diff**2).mean(axis=1))]
        )
        ends.append(end - 1)
    return np.asarray(ends, dtype=int), np.asarray(features).reshape(
        (-1, len(RAW + DELTA))
    )


def current_window(d, end):
    """Only carry advice until the next hop on an uninterrupted running stream."""
    n = len(d["ms"])
    if not 0 <= end < n or n - 1 - end >= 50:
        return False
    for i in range(end, n):
        if not d["valid"][i] or d["faults"][i] or d["state"][i] != 1:
            return False
        if i > end and (
            (d["seq"][i] - d["seq"][i - 1]) % 256 != 1
            or not 4 <= d["ms"][i] - d["ms"][i - 1] <= 16
        ):
            return False
    return True
