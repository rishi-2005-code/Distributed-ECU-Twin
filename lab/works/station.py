"""Two VFD pumps on a common discharge, independent inflow and volume balance."""

import itertools

import numpy as np
from scipy.optimize import nnls

from . import finding, items, number, series, whole


def forecast(spec, volume, limit, capacity):
    """Track routed rainfall and spill, drawing correlated weather within each event."""
    rain = np.asarray([number(x, 0, 500) for x in items(spec["rain_mm"], 1, 168)])
    area = number(spec["area_m2"], 1, 1e8)
    coef = number(spec["runoff"], 0, 1)
    carry = number(spec["carry"], 0, 0.999)
    prior = number(spec["initial_runoff_m3"])
    base = number(spec["base_m3h"], 0, 1e6)
    sig = number(spec["rain_sigma"], 0, 1)
    derate = number(spec["max_derating"], 0, 1)
    count = 2048
    rng = np.random.default_rng(whole(spec["seed"]))
    rain_factor = rng.lognormal(-(sig**2) / 2, sig, count)
    pump = capacity * rng.uniform(1 - derate, 1, count)
    pool = np.full(count, float(volume))
    total = np.zeros(count)
    stored = prior
    out = []
    for i, r in enumerate(rain, 1):
        gross = stored + r * area * coef * rain_factor / 1000
        stored = carry * gross
        inflow = base + gross - stored
        pool = np.maximum(pool + inflow - pump, 0)
        total += np.maximum(pool - limit, 0)
        pool = np.minimum(pool, limit)
        out.append(
            dict(
                hour=i,
                inflow=np.quantile(inflow, [0.05, 0.5, 0.95]).tolist(),
                wet=np.quantile(pool, [0.05, 0.5, 0.95]).tolist(),
                spill_fraction=float(np.mean(total > 0)),
            )
        )
    return dict(
        draws=count,
        hourly=out,
        spill_m3=np.quantile(total, [0.05, 0.5, 0.95]).tolist(),
        spill_fraction=out[-1]["spill_fraction"],
        capacity_m3h=capacity,
    )


def study(spec):
    records = items(spec["intervals"], 8)
    n = len(records)
    dt = number(spec["interval_s"], 1, 3600)
    limit = number(spec["storage_m3"], 0.1, 1e7)
    volume = [number(spec["initial_m3"], 0, limit)]
    head = []
    speed = []
    observed = []
    command = []
    actual = []
    downstream = []
    suction = []
    vibration = []
    for i, r in enumerate(records, 1):
        if number(r["end_s"]) != i * dt:
            raise ValueError("Missing or uneven intervals")
        head.append(number(r["head_m"], 0.01, 1000))
        speed.append(series(r["speed_pu"], 2, 0, 1.2))
        command.append(series(r["command_pu"], 2, 0, 1.2))
        actual.append(number(r["input_kw"], 0, 1e6))
        downstream.append(number(r["downstream_m3h"], 0, 1e6))
        vibration.append(number(r["vibration_mg"], 0, 1e6))
        suction.append(number(r["npsha_m"], -100, 2000))
        end = number(r["wet_m3"], 0, limit)
        observed.append(number(r["inlet_m3h"], 0, 1e6) + (volume[-1] - end) * 3600 / dt)
        volume.append(end)
    h = np.asarray(head)
    u = np.asarray(speed)
    y = np.asarray(observed)
    shut = np.array(series(spec["shutoff_m"], 2, 0.1, 1000))
    k = np.array(series(spec["curve_k"], 2, 1e-7, 1e3))
    bep = np.array(series(spec["bep_m3h"], 2, 0.1, 1e6))
    eta = np.array(series(spec["peak_wire_eff"], 2, 0.05, 1))
    req = np.array(series(spec["npshr_m"], 2, 0.1, 200))

    def curves(u, h):
        return np.sqrt(np.maximum(0, shut * u**2 - h) / k)

    q = curves(u, h[:, None])
    tolerance = number(spec["noise_m3h"], 0.001, 1000)
    if (y < -tolerance).any() or np.any((q.sum(axis=1) == 0) & (y > tolerance)):
        raise ValueError("Check level, flow or head calibration before fitting")

    # A joint run alone rarely identifies two scales. Refuse ill-conditioned estimates.
    def fit(a, t):
        if np.linalg.matrix_rank(a) < 2 or np.linalg.cond(a) > 40:
            return None
        return nnls(a, t)[0]

    scale = fit(q, y)
    alerts = []
    for j in range(2):
        request = np.asarray(command)[:, j] > 0.1
        failed = int((request & (u[:, j] < 0.05)).sum())
        if failed:
            alerts.append(
                finding(
                    "Pump " + str(j + 1),
                    "Start request without speed",
                    failed,
                    "intervals",
                    "Review interlocks, tachometer and starter event log",
                )
            )
    gap = y - np.array(downstream)
    if np.median(gap) > tolerance:
        alerts.append(
            finding(
                "Pipe",
                "Unaccounted flow",
                np.median(gap),
                "m³/h",
                "Check meter bias, time alignment, bypass and leakage",
            )
        )
    surveys = items(spec["sediment"], 2, 100)
    day = [number(r["day"]) for r in surveys]
    depth = [number(r["mm"], 0, 1e5) for r in surveys]
    if min(np.diff(day)) <= 0:
        raise ValueError("Survey days must increase")
    slope = (depth[-1] - depth[0]) / (day[-1] - day[0])
    if depth[-1] > number(spec["cleaning_mm"], 0, 1e5):
        alerts.append(
            finding(
                "Sump",
                "Sediment depth",
                depth[-1],
                "mm",
                "Confirm sludge survey and lost storage volume",
            )
        )
    margin = np.asarray(suction)[:, None] - req * u * u
    cav = (
        (margin < 0)
        & (q > 0)
        & (np.asarray(vibration)[:, None] > number(spec["vibration_limit_mg"]))
    )
    if cav.any():
        alerts.append(
            finding(
                "Suction",
                "Low NPSH margin with high vibration",
                margin[cav].min(),
                "m",
                "Check suction restriction, air ingress and cavitation",
            )
        )
    result = dict(
        balance_m3h=y.tolist(),
        alerts=alerts,
        sludge_mm_day=slope,
        identifiable=scale is not None,
        intervals=n,
        standby=[
            "No request"
            if not any(row[j] > 0.1 for row in command)
            else "Missed start"
            if any(
                a[j] > 0.1 and b[j] < 0.05 for a, b in zip(command, speed, strict=True)
            )
            else "Speed observed"
            for j in range(2)
        ],
    )
    if scale is None:
        return dict(
            **result,
            reason="Independent speed or solo-pump records required",
            forecast=None,
        )
    pivot = n // 2
    a = fit(q[:pivot], y[:pivot])
    cut = 3 * n // 4
    b = fit(q[pivot:cut], y[pivot:cut])
    if (
        a is None
        or b is None
        or np.linalg.matrix_rank(q[cut:]) < 2
        or np.linalg.cond(q[cut:]) > 40
    ):
        return dict(
            **result,
            reason="Need independent pump observations in training and validation segments",
            forecast=None,
        )
    for j in range(2):
        if b[j] < a[j] * 0.85 and (a[j] - b[j]) * np.mean(q[:, j]) > tolerance:
            alerts.append(
                finding(
                    f"Pump {j + 1}",
                    "Capacity loss at matched head",
                    100 * (1 - b[j] / a[j]),
                    "%",
                    "Check for blockage, wear and speed feedback error",
                )
            )
    # Evaluate the early calibration on a later period before proposing any update.
    result["validation_mae_m3h"] = float(abs(q[cut:] @ a - y[cut:]).mean())
    scale = b
    err = float(abs(q[cut:] @ scale - y[cut:]).mean())
    result.update(
        scale=scale.tolist(),
        validation_intervals=n - cut,
        nominal_mae_m3h=float(abs(q[cut:].sum(axis=1) - y[cut:]).mean()),
        proposed_mae_m3h=err,
        virtual_flow_m3h=(q * scale).tolist(),
    )
    rate = number(spec["target_m3h"], 0, 1e6)
    design = number(spec["evaluation_head_m"], 0.01, 1000)

    def estimate(u, h):
        flow = curves(u, h) * scale
        ratio = np.divide(flow, bep * u, out=np.zeros_like(flow), where=u > 0)
        eff = eta * np.maximum(0.18, 1 - 0.85 * (ratio - 1) ** 2)
        return flow, ratio, (0.002725 * h * flow / eff).sum(axis=-1)

    flow, ratio, power = estimate(u, h[:, None])
    result.update(
        bep_ratio=ratio.tolist(),
        power_mae_kw=float(abs(power - actual).mean()),
        efficiency_pct=float(100 * 0.002725 * (h * y).sum() / sum(actual))
        if sum(actual)
        else None,
    )
    mode = []
    for pair in itertools.product([0, 0.6, 0.7, 0.8, 0.9, 1], repeat=2):
        speeds = np.array(pair)
        f, r, w = estimate(speeds, design)
        if any((speeds > 0) & (f == 0)):
            continue
        mode.append(
            dict(speed=list(pair), flow=float(f.sum()), kw=float(w), bep=r.tolist())
        )
    if err > tolerance or any(scale > 1.4) or any(scale <= 0):
        return dict(
            **result,
            reason="Recent data do not support a stable pump curve",
            forecast=None,
        )
    possible = [
        x
        for x in mode
        if x["flow"] >= rate and all(r == 0 or 0.7 <= r <= 1.25 for r in x["bep"])
    ]
    capacity = max(x["flow"] for x in mode)
    result.update(
        modes=mode,
        candidate=min(possible, key=lambda m: m["kw"], default=None),
        forecast=forecast(spec["weather"], volume[-1], limit, capacity),
    )
    return result
