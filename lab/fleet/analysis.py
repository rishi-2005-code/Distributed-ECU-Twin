"""Operating-point models and advisory analytics. No control or alarm writes."""

import math
from collections import Counter

import numpy as np

from ..rotating import analyze, read_burst

CHANNELS = ("vibration_mg", "rise_c", "amps", "kw")
HORIZONS = (24, 168, 720, 2160)
LIMITS = {
    "rpm": (0, 1e5),
    "temp_c": (-60, 300),
    "ambient_c": (-60, 100),
    "kw": (0, 1e6),
    "amps": (0, 1e6),
    "vibration_mg": (0, 1e6),
    "load_pct": (0, 200),
    "seconds": (0.001, 86400),
    "hours": (0, 1e7),
    "pf": (0, 1),
    "volts": (0, 1e6),
    "kva": (0, 1e6),
    "voltage_thd_pct": (0, 1000),
    "kvar": (-1e6, 1e6),
    "flow_m3h": (0, 1e7),
    "head_m": (0, 1e5),
    "thd_pct": (0, 1000),
    "imbalance_pct": (0, 200),
    "voltage_imbalance_pct": (0, 200),
    "output_units": (0, 1e9),
    "bearing_mg": (0, 1e6),
    "sideband_dbc": (-250, 50),
    "shaft_mg": (0, 1e6),
}
REQUIRED = ("rpm", "temp_c", "kw", "amps", "vibration_mg", "seconds")
CAUSES = {
    "Bearing wear": ("BRG", "M03", {"vibration": 0.65, "heat": 0.38, "envelope": 2.3}),
    "Imbalance or mounting": (
        "MOUNT",
        "M03",
        {"vibration": 0.83, "shaft": 1.4, "heat": -0.24},
    ),
    "Drag or obstruction": (
        "SEAL",
        "M01",
        {"power": 0.85, "current": 0.53, "heat": 0.18, "vibration": 0.18},
    ),
    "Winding or supply": (
        "ELEC",
        "M02",
        {"heat": 0.86, "unbalance": 1.6, "current": 0.36},
    ),
    "Rotor asymmetry": (
        "ROTOR",
        "M09",
        {"sidebands": 2.4, "current": 0.25, "vibration": 0.2},
    ),
    "Sensor or connection": ("SENSOR", "M04", {"invalid": 4}),
}


def number(x, low=0, high=1e12):
    if type(x) not in (float, int) or not math.isfinite(x) or not low <= x <= high:
        raise ValueError(f"Number outside {low} to {high}")
    return x


def reading(d):
    if (
        not isinstance(d, dict)
        or not set(REQUIRED) <= d.keys()
        or set(d) - set(LIMITS) - {"flags"}
    ):
        raise ValueError("Invalid reading fields")
    x = {k: number(v, *LIMITS[k]) for k, v in d.items() if k != "flags"}
    if type(d.get("flags", 0)) is not int or d.get("flags", 0) < 0:
        raise ValueError("Invalid sensor flags")
    x["flags"] = d.get("flags", 0)
    x["rise_c"] = x["temp_c"] - x.get("ambient_c", 0)
    return x


def mode(x):
    if x["rpm"] < 1:
        return "idle"

    def band(key, step):
        return str(round(x[key] / step)) if key in x else "?"

    return "/".join(
        [
            band("rpm", 100),
            band("load_pct", 10),
            band("ambient_c", 5),
            band("head_m", 5),
        ]
    )


def quality(x, previous):
    if x["flags"]:
        return "Device fault mask " + str(x["flags"])
    if (
        "kva" in x
        and "pf" in x
        and abs(x["kw"] - x["kva"] * x["pf"]) > max(0.001, 0.03 * x["kva"])
    ):
        return "Check power factor and channel timing"
    if x["kw"] > 0 and x["amps"] == 0:
        return "Power without current"
    if x["rpm"] > 30 and x["vibration_mg"] == 0:
        return "Silent accelerometer"
    recent = [*previous[-7:], x]
    if len(recent) == 8:
        for key in ("vibration_mg", "amps", "rpm"):
            if len({r[key] for r in recent}) == 1 and np.ptp(
                [r["kw"] for r in recent]
            ) > max(0.03, x["kw"] * 0.5):
                return "Check frozen " + key + " channel"
    return ""


def fit(rows):
    if (
        len(rows) < 6
        or len({mode(r) for r in rows}) != 1
        or any(r["flags"] for r in rows)
    ):
        raise ValueError("Need six reviewed healthy records at one operating point")
    from ..pilot.condition import learn

    a = np.array([[r[k] for k in CHANNELS] for r in rows])
    return dict(
        mask=learn(a),
        n=len(a),
        mean=a.mean(0).tolist(),
        variance=a.var(0).tolist(),
        mode=mode(rows[0]),
    )


def pool(updates):
    """Federated sufficient statistics. Weighted variance includes between-site shifts."""
    if len(updates) < 2 or len({u["site"] for u in updates}) != len(updates):
        raise ValueError("Distinct sites required")
    pairs = {(u["model"]["mode"], u["family"]) for u in updates}
    if len(pairs) != 1:
        raise ValueError("Cannot pool dissimilar assets")
    n = 0
    m = np.zeros(4)
    v = np.zeros(4)
    for u in updates:
        z = u["model"]
        count = number(z["n"], 6, 10000000)
        if type(count) is not int or len(z["mean"]) != 4 or len(z["variance"]) != 4:
            raise ValueError("Invalid moments")
        means = np.array([number(t, -400, 1e6) for t in z["mean"]])
        variances = np.array([number(t, 0, 1e12) for t in z["variance"]])
        v += count * variances + (m - means) ** 2 * n * count / (n + count)
        m += (means - m) * count / (n + count)
        n += count
    return dict(n=n, mean=m.tolist(), variance=(v / n).tolist(), mode=pairs.pop()[0])


def diagnosis(x, baseline, fault=""):
    if fault:
        e = {"invalid": 1}
    elif x["rpm"] < 1 or not baseline or baseline["mode"] != mode(x):
        return dict(
            state="Idle" if x["rpm"] < 1 else "Learning",
            score=None,
            causes=[],
            evidence={},
            fault="",
        )
    else:
        mu = np.array(baseline["mean"])
        floor = np.maximum(
            np.abs(mu) * [0.07, 0, 0.06, 0.06], [0.8, 1.5, 0.003, 0.00002]
        )
        scale = np.maximum(floor, np.sqrt(baseline["variance"]))
        z = np.clip((np.array([x[k] for k in CHANNELS]) - mu) / scale, 0, 10)
        e = dict(zip(("vibration", "heat", "current", "power"), z.tolist()))
        e.update(
            unbalance=max(0, (x.get("imbalance_pct", 0) - 3) / 2),
            shaft=x.get("shaft_mg", 0) / 25,
            envelope=x.get("bearing_mg", 0) / 7,
            sidebands=max(0, (x.get("sideband_dbc", -100) + 45) / 10),
        )
    e = {k: round(min(10, float(v)), 3) for k, v in e.items()}
    rank = []
    for label, (part, note, weights) in CAUSES.items():
        # Additive log evidence, zero-evidence reference. Contributions sum to the log score.
        why = {k: round(e[k] * w, 3) for k, w in weights.items() if e.get(k)}
        if why:
            rank.append(
                dict(
                    label=label,
                    part=part,
                    note=note,
                    terms=why,
                    support=round(sum(why.values()), 3),
                )
            )
    rank.sort(key=lambda row: row["support"], reverse=True)
    worst = max(e.values(), default=0)
    state = (
        "Check sensor"
        if fault
        else "Urgent"
        if worst >= 6
        else "Inspect"
        if worst >= 3
        else "Normal"
    )
    return dict(
        state=state,
        score=None if fault else max(0, round(100 - 10 * worst)),
        causes=rank[:3] if worst >= 3 or fault else [],
        evidence=e,
        fault=fault,
    )


def survival(cohort, age):
    """Conditional Kaplan-Meier estimate using operating hours, respecting right censoring."""
    result = {str(h): None for h in HORIZONS}
    if age is None:
        return result
    events = Counter(t for t, failed in cohort if failed and t > age)
    exits = Counter(t for t, _ in cohort if t > age)
    at_risk = sum(exits.values())
    if at_risk < 10:
        return result
    s = 1.0
    times = iter(sorted(exits))
    t = next(times, None)
    for h in HORIZONS:
        while t is not None and t <= age + h:
            s *= 1 - events[t] / at_risk
            at_risk -= exits[t]
            t = next(times, None)
        if at_risk >= 5 or s == 0:
            result[str(h)] = round(1 - s, 5)
    return result


def median_remaining(cohort, age):
    """Median time to a recorded failure, conditional on surviving to this age."""
    if age is None:
        return None
    exits = Counter(t for t, _ in cohort if t > age)
    events = Counter(t for t, b in cohort if b and t > age)
    n = sum(exits.values())
    if n < 10:
        return None
    prob = 1.0
    for t in sorted(exits):
        if n < 5:
            break
        prob *= 1 - events[t] / n
        if prob <= 0.5 + 1e-12:
            return round(t - age, 2)
        n -= exits[t]
    return None


def energy(rows, asset):
    totals = Counter()
    pump_energy = shaft_energy = hydraulic = productive = 0
    for r in rows:
        h = r["seconds"] / 3600
        if r["flags"]:
            totals["invalid_h"] += h
            continue
        k = r["kw"] * h
        totals["kwh"] += k
        totals["duration_h"] += h
        totals["peak_kw"] = max(totals["peak_kw"], r["kw"])
        if r["rpm"] < 1:
            totals["idle_kwh"] += k
        if "output_units" in r:
            totals["units"] += r["output_units"]
            productive += k
        if "flow_m3h" in r:
            volume = r["flow_m3h"] * h
            totals["m3"] += volume
            pump_energy += k
            if "head_m" in r:
                hydraulic += 9.81 * volume * r["head_m"] / 3600
                shaft_energy += k
    cost = asset.get("tariff")
    factor = asset.get("carbon")
    reference = asset.get("target_kwh_m3")
    return dict(
        **{
            k: round(totals[k], 6)
            for k in (
                "duration_h",
                "invalid_h",
                "kwh",
                "peak_kw",
                "idle_kwh",
                "m3",
                "units",
            )
        },
        rupees=round(totals["kwh"] * cost, 2) if cost is not None else None,
        kg_co2e=round(totals["kwh"] * factor, 4) if factor is not None else None,
        kwh_per_unit=round(productive / totals["units"], 5)
        if totals["units"]
        else None,
        kwh_m3=round(pump_energy / totals["m3"], 5) if totals["m3"] else None,
        wire_to_water_pct=round(100 * hydraulic / shaft_energy, 2)
        if shaft_energy
        else None,
        excess_inr=round(max(0, pump_energy - reference * totals["m3"]) * cost, 2)
        if reference is not None and cost is not None and totals["m3"]
        else None,
    )


def scenario(x, asset, speed_pct=100, load_pct=100, ambient_c=25, hours=8):
    """Centrifugal affinity approximation at similar operating points."""
    if not x or x["flags"] or not x["rpm"]:
        raise ValueError("A valid rotating record is required")
    f = number(speed_pct, 50, 120) / 100
    load = number(load_pct, 50, 150) / 100
    ambient = number(ambient_c, -30, 70)
    dt = number(hours, 0, 8760)
    pump = asset["kind"] == "pump"
    ratio = f ** (3 if pump else 1) * load
    k = x["kw"] * dt
    return dict(
        rpm=round(f * x["rpm"]),
        kw=round(x["kw"] * ratio, 4),
        change_kwh=round(k * (ratio - 1), 4),
        change_inr=round(k * (ratio - 1) * asset["tariff"], 2)
        if "tariff" in asset
        else None,
        change_kg=round(k * (ratio - 1) * asset["carbon"], 3)
        if "carbon" in asset
        else None,
        m3=round(x["flow_m3h"] * f * dt, 2) if pump and "flow_m3h" in x else None,
        head_m=round(x["head_m"] * f**2, 2) if pump and "head_m" in x else None,
        thermal_proxy_c=round(ambient + max(0, x["rise_c"]) * ratio**2, 1)
        if "ambient_c" in x
        else None,
        assumption="Constant efficiency, negligible static head for pumps. Temperature assumes fixed cooling and losses proportional to power squared. Screening only.",
    )


def waveform(path, mains=50, poles=4):
    wave = read_burst(path)
    a = analyze(wave, mains, poles)
    currents = np.array(a["phase_a_rms"])

    def distortion(key):
        x = wave[key]
        f = np.fft.rfftfreq(len(x), 1 / a["sample_hz"])
        y = np.abs(np.fft.rfft(np.hanning(len(x)) * (x - x.mean()))) ** 2
        tones = [
            y[np.abs(f - i * mains) < 1.5].sum()
            for i in range(1, min(41, int(f[-1] / mains) + 1))
        ]
        if tones[0] < 1e-8:
            raise ValueError("Current fundamental missing")
        return float(100 * np.sqrt(sum(tones[1:]) / tones[0]))

    if currents.min() <= 0:
        raise ValueError("Check phase inputs")
    return dict(
        rpm=float(wave["rpm"].mean()),
        amps=float(currents.mean()),
        seconds=a["span_s"],
        thd_pct=max(distortion(k) for k in ("ia", "ib", "ic")),
        imbalance_pct=float(
            100 * max(abs(currents - currents.mean())) / currents.mean()
        ),
        vibration_mg=float(np.linalg.norm(a["rms_mg"])),
        shaft_mg=a["shaft_order"][1],
        bearing_mg=a["envelope_peak"][1],
        **(
            {"sideband_dbc": max(t["dbc"] for t in a["sidebands"])}
            if a["sidebands"]
            else {}
        ),
    )
