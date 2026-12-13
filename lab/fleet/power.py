"""Offline six-channel metering and constrained pump scheduling. No actuation."""

import math

import numpy as np

from .analysis import number


def meter(path, mains=50):
    """Phase-to-neutral volts, amperes, seconds. Positive P into the load, Q lagging."""
    number(mains, 45, 65)
    with path.open() as handle:
        if handle.readline().strip() != "s,va,vb,vc,ia,ib,ic":
            raise ValueError("Expected s,va,vb,vc,ia,ib,ic")
        data = np.loadtxt(handle, delimiter=",", ndmin=2, comments=None)
    if data.shape[1] != 7 or len(data) < 200 or not np.isfinite(data).all():
        raise ValueError("Expected simultaneous finite measurements")
    t = data[:, 0]
    dt = np.diff(t)
    duration = len(t) * dt.mean()
    cycles = round(duration * mains)
    if (
        dt.min() <= 0
        or np.ptp(dt) > dt.mean() * 0.001
        or cycles < 10
        or abs(duration * mains - cycles) > 0.001
        or 40 * cycles >= len(t) / 2
    ):
        raise ValueError(
            "Need uniform whole cycles, at least 10 cycles and >80 samples per cycle"
        )
    values = data[:, 1:]
    rms = np.sqrt((values**2).mean(0))
    v, i = rms[:3], rms[3:]
    tones = (
        np.fft.rfft(values, axis=0)[cycles * np.arange(1, 41)] * math.sqrt(2) / len(t)
    )
    if np.any(abs(tones[0]) < 1e-6):
        raise ValueError("Missing phase fundamental")
    thd = 100 * np.linalg.norm(tones[1:], axis=0) / abs(tones[0])
    kva = float(v @ i / 1000)
    kw = float(np.sum(values[:, :3] * values[:, 3:], axis=1).mean() / 1000)
    if kw < 0:
        raise ValueError("Check phase polarity. Exporting power is unsupported.")
    kvar = float((tones[0, :3] @ tones[0, 3:].conj()).imag / 1000)

    def imbalance(x):
        return float(100 * abs(x - x.mean()).max() / x.mean())

    return dict(
        kw=kw,
        kva=kva,
        kvar=kvar,
        pf=min(kw / kva, 1),
        amps=float(i.mean()),
        volts=float(v.mean()),
        seconds=float(duration),
        thd_pct=float(thd[3:].max()),
        voltage_thd_pct=float(thd[:3].max()),
        imbalance_pct=imbalance(i),
        voltage_imbalance_pct=imbalance(v),
    )


def optimize(asset, volume_m3, head_m, hours, limit_kw, tariffs=None, minimum_speed=80):
    """Grid search fixed speed, divisible hours and no start costs or storage constraints."""
    x = asset["reading"]
    if (
        asset["kind"] != "pump"
        or not x.get("flow_m3h")
        or not x.get("head_m")
        or not x.get("kw")
        or not x.get("rpm")
        or x["flags"]
        or asset["stale"]
    ):
        raise ValueError("Need current, valid pump power, flow and head")
    if (
        type(hours) is not int
        or not 1 <= hours <= 168
        or type(minimum_speed) is not int
        or not 50 <= minimum_speed <= 100
    ):
        raise ValueError("Use 1–168 whole hours and 50–100% minimum speed")
    demand = number(volume_m3, 0.001)
    head = number(head_m)
    peak = number(limit_kw, 0.001)
    if tariffs is None:
        tariffs = [asset.get("tariff")] * hours
    if not isinstance(tariffs, list) or len(tariffs) != hours:
        raise ValueError("Supply one tariff per hour")
    rates = [number(r) for r in tariffs]
    best = None
    for speed in range(minimum_speed, 101):
        factor = speed / 100
        kw = x["kw"] * factor**3
        dt = demand / (x["flow_m3h"] * factor)
        if kw > peak or dt > hours or x["head_m"] * factor**2 < head:
            continue
        remaining = dt
        duty = [0.0] * hours
        for h in sorted(range(hours), key=rates.__getitem__):
            duty[h] = min(1, remaining)
            remaining -= duty[h]
        cost = kw * sum(d * r for d, r in zip(duty, rates))
        if best is None or (cost, kw * dt) < (best["cost_inr"], best["kwh"]):
            best = dict(
                speed_pct=speed,
                rpm=round(x["rpm"] * factor),
                kw=kw,
                kwh=kw * dt,
                head_m=x["head_m"] * factor**2,
                volume_m3=demand,
                cost_inr=cost,
                duty_hours=duty,
            )
    if not best:
        raise ValueError(
            "No feasible operating point for this volume, head, peak and time window"
        )
    baseline = x["kw"] * demand / x["flow_m3h"]
    best.update(
        delta_kwh=best["kwh"] - baseline,
        delta_kg=(best["kwh"] - baseline) * asset["carbon"]
        if "carbon" in asset
        else None,
    )
    return best
