"""Engineering screens for a matched water circuit. No learned failure probabilities."""

import numpy as np

from ..works import items, number, whole
from .bench import KEYS


def inverse(cal, rpm, kw):
    """Infer a flow proxy using only drive telemetry at run time."""
    speed = number(rpm, 0, 1e5) / number(cal["rated_rpm"], 1, 1e5)
    idle = number(cal["idle_kw"], 0, 1e6)
    x, y = [], []
    for row in items(cal["map"], 3, 120):
        u = number(row["rpm"], 1, 1e5) / cal["rated_rpm"]
        x.append((number(row["kw"], idle, 1e6) - idle) / u**3)
        y.append(number(row["flow_m3h"], 0, 1e6) / u)
    if min(np.diff(x)) <= 0 or min(np.diff(y)) <= 0:
        raise ValueError("Need a unique increasing pump power curve")
    duty = number(cal["healthy_m3h"], 0.001, y[-1])
    if duty < y[0]:
        raise ValueError("Reference outside calibration")
    error = number(cal["power_error_kw"], 1e-10, 1e6)
    low = number(cal["min_speed"], 0.01, 1)
    high = number(cal["max_speed"], low, 1.5)
    net = number(kw, 0, 1e6) - idle
    if not low <= speed <= high:
        return dict(status="Withheld", reason="Speed outside calibration")
    powers = [(net + i * error) / speed**3 for i in (-1, 0, 1)]
    if powers[0] < x[0] or powers[-1] > x[-1]:
        return dict(status="Withheld", reason="Power outside calibrated map")
    lower, flow, upper = map(float, speed * np.interp(powers, x, y))
    expected = duty * speed
    status = (
        "Underload"
        if upper < 0.85 * expected
        else "Overload"
        if lower > 1.15 * expected
        else "Within band"
    )
    return dict(
        status=status,
        estimated_m3h=round(flow, 4),
        power_bounds_m3h=[round(lower, 4), round(upper, 4)],
        deviation_pct=round(100 * (flow / expected - 1), 2),
    )


def reading(row):
    return {
        k: number(row[k], lo, hi)
        for k, (lo, hi) in zip(
            KEYS, [(0, 1e5), (0, 1e6), (0, 1e5), (0, 1e6), (0, 1e6), (-50, 250)]
        )
    }


def diagnose(row, baseline):
    b = reading(baseline)
    x = reading(row)
    if min(b[k] for k in KEYS[:-1]) <= 0:
        raise ValueError("Use a running healthy reference")

    def unknown(why):
        return dict(state="Withheld", reason=why, hypotheses=[], signals=[])

    if b["head_m"] * b["flow_m3h"] * 9.80665 / 3600 > b["kw"]:
        return unknown("Check healthy reference power balance")
    if not x["kw"] or abs(x["rpm"] / b["rpm"] - 1) > 0.05:
        return unknown("Need matched running speed")
    efficiency = x["flow_m3h"] * x["head_m"] * 9.80665 / 3600 / x["kw"]
    if efficiency > 1:
        return unknown("Hydraulic output exceeds electrical input")
    signals = []

    def test(name, condition):
        if condition:
            signals.append(name)
        return condition

    q = test("Low delivery", x["flow_m3h"] < 0.82 * b["flow_m3h"])
    h = test("High head", x["head_m"] > 1.16 * b["head_m"])
    lost = test("Low head", x["head_m"] < 0.8 * b["head_m"])
    under = test("Low input", x["kw"] < 0.89 * b["kw"])
    over = test("High input", x["kw"] > 1.14 * b["kw"])
    vib = test("Housing vibration", x["vibration_mg"] > 1.65 * b["vibration_mg"])
    hot = test("Case temperature", x["case_c"] - b["case_c"] > 7)
    causes = []

    def match(name, condition, action):
        if condition:
            causes.append(dict(name=name, inspect=action))

    match(
        "Delivery restriction",
        q and h and (under or vib),
        "Compare discharge line and valve position with the duty log.",
    )
    match(
        "Hydraulic degradation",
        q and lost and (under or vib),
        "Check suction conditions, entrained gas and impeller wear.",
    )
    match(
        "Mechanical drag",
        over and vib,
        "Review bearing vibration, lubrication and alignment.",
    )
    if "cooling_mps" in row and "cooling_mps" in baseline:
        weak = test(
            "Low cooling airflow",
            number(row["cooling_mps"], 0, 100)
            < 0.7 * number(baseline["cooling_mps"], 0.001, 100),
        )
        match(
            "Cooling loss",
            hot and weak,
            "Inspect the cooling path and confirm sensor contact.",
        )
    if causes and len(signals) < 2:
        causes.clear()
    return dict(
        state="Inspect" if causes else "Unresolved" if signals else "Matched",
        signals=signals,
        hypotheses=causes,
        efficiency_pct=round(100 * efficiency, 2),
    )


def lifetime(spec, history, future):
    """Cumulative equivalent damage. Assume future duty cycle repeats."""
    c = number(spec["dynamic_rating_n"], 1, 1e8)
    rated = number(spec["insulation_hours"], 1, 1e8)
    ref = number(spec["ref_c"], -30, 250)
    p = (
        3
        if spec["bearing"] == "ball"
        else 10 / 3
        if spec["bearing"] == "roller"
        else None
    )
    if p is None:
        raise ValueError("Unknown bearing")
    band = number(spec["load_error_pct"], 0, 50) / 100
    temp = number(spec["winding_error_c"], 0, 30)

    def block(records):
        values = []
        for r in items(records, 1, 10000):
            hours = number(r["hours"], 1e-8, 1e6)
            rpm = number(r["rpm"], 0, 1e5)
            load = number(r["load_n"], 0, 1e8)
            winding = number(r["winding_c"], -50, 300)
            values.append(
                [
                    hours,
                    60 * rpm * hours * (load / c) ** p / 1e6,
                    hours * 2 ** ((winding - ref) / 10) / rated,
                ]
            )
        return np.sum(values, axis=0)

    past = block(history)
    duty = block(future)
    rates = duty[1:] / duty[0]
    initial = np.array(
        [number(spec[k], 0, 1) for k in ("bearing_used", "winding_used")]
    )

    def remaining(scale):
        burn = rates * scale
        return np.divide(
            np.maximum(0, 1 - initial - past[1:] * scale),
            burn,
            out=np.full_like(burn, np.inf),
            where=burn > 0,
        )

    nominal = remaining(np.ones(2))
    if np.any(initial + past[1:] >= 1):
        nominal[initial + past[1:] >= 1] = 0
    rng = np.random.default_rng(73)
    scale = np.column_stack(
        (
            (1 + rng.uniform(-band, band, 2000)) ** p,
            2 ** (rng.uniform(-temp, temp, 2000) / 10),
        )
    )
    samples = np.where(initial + past[1:] * scale >= 1, 0, remaining(scale)).min(axis=1)
    limit = number(spec["horizon_h"], 1, 1e7)

    def show(v):
        return round(float(v), 2) if v <= limit else None

    return dict(
        damage=dict(
            zip(("bearing", "winding"), (initial + past[1:]).round(7).tolist())
        ),
        limiting=("Bearing", "Winding")[int(np.argmin(nominal))],
        hours=show(min(nominal)),
        sensitivity_h=[show(x) for x in np.quantile(samples, [0.05, 0.5, 0.95])],
        horizon_h=limit,
        beyond_fraction=round(float(np.mean(samples > limit)), 4),
    )


def study(data):
    current = reading(data["measurement"])
    if "cooling_mps" in data["measurement"]:
        current["cooling_mps"] = number(data["measurement"]["cooling_mps"], 0, 100)
    result = diagnose(current, data["baseline"])
    est = inverse(data["calibration"], current["rpm"], current["kw"])
    if "estimated_m3h" in est:
        est["measured_difference_m3h"] = round(
            est["estimated_m3h"] - current["flow_m3h"], 4
        )
    out = dict(measurement=current, diagnosis=result, sensorless=est)
    if "life" in data:
        life = data["life"]
        out["life"] = lifetime(life["spec"], life["history"], life["future"])
    if "bench" in data:
        b = data["bench"]
        import re

        if not re.fullmatch("[0-9a-f]{64}", b["sha256"]):
            raise ValueError("Need P1 digest")
        out["bench"] = dict(sha256=b["sha256"], window=whole(b["window"], 0, 99))
    return out
