"""Read-only import dispatcher. Runtime and training outputs have distinct provenance."""

import json
from functools import lru_cache

from ..data import ROOT
from ..fleet.store import sha
from ..water import model as pump_model
from . import edge, examples, lifetime, motor, portfolio, station

MODULES = {
    "pump_twin": pump_model.study,
    "station": station.study,
    "motor": motor.observer,
    "recorder": motor.record,
    "portfolio": portfolio.optimize,
    "service": portfolio.vendors,
    "life": lifetime.system,
    "timing": edge.deadlines,
    "capture": edge.decode,
}


def analyze(data):
    if (
        not isinstance(data, dict)
        or data.get("origin") not in ("synthetic", "import")
        or len(data) < 2
        or set(data) - {"origin"} - MODULES.keys()
    ):
        raise ValueError("Set origin and supply one or more recognized studies")
    report = dict(
        source="Synthetic exercise"
        if data["origin"] == "synthetic"
        else "Unverified import",
        digest=sha(data),
        findings=[],
    )
    if "station" in data:
        try:
            spec = data["station"]
            for field in ("evaluation_head_m", "storage_m3", "target_m3h"):
                if field not in spec:
                    raise ValueError("Check station field " + field)
            if "rain_mm" not in spec["weather"]:
                raise ValueError("Supply hourly rain forecast")
        except (KeyError, TypeError) as err:
            raise ValueError("Check station and weather fields") from err
    for name, fn in MODULES.items():
        if name not in data:
            continue
        try:
            report[name] = fn(data[name])
        except (
            KeyError,
            TypeError,
            IndexError,
            ArithmeticError,
            AttributeError,
        ) as err:
            raise ValueError("Check input fields for " + name) from err
        if name in ("station", "motor", "recorder"):
            report["findings"].extend(
                dict(study=name, **x) for x in report[name]["alerts"]
            )
    if "station" in data:
        spec = data["station"]
        report.update(
            head_m=spec["evaluation_head_m"],
            storage_m3=spec["storage_m3"],
            target_m3h=spec["target_m3h"],
            rain_mm=spec["weather"]["rain_mm"],
        )
        if "forecast" in report["station"] and report["station"]["forecast"]:
            # Matched random draws isolate the effect of restoring each pump scale.
            s = report["station"]
            scales = s["scale"]
            from math import sqrt

            curves = [
                sqrt(max(0, h - spec["evaluation_head_m"]) / k)
                for h, k in zip(spec["shutoff_m"], spec["curve_k"], strict=True)
            ]
            s["recovery"] = []
            for j in range(2):
                rate = sum(
                    q * (max(1, b) if i == j else b)
                    for i, (q, b) in enumerate(zip(curves, scales, strict=True))
                )
                projected = station.forecast(
                    spec["weather"],
                    spec["intervals"][-1]["wet_m3"],
                    spec["storage_m3"],
                    rate,
                )
                s["recovery"].append(
                    dict(
                        pump=j + 1,
                        capacity_m3h=rate,
                        spill_fraction=projected["spill_fraction"],
                    )
                )
    report["scope"] = (
        "Separate engineering screens. Confirm each hypothesis against the referenced measurements. No release, switching or claim submission."
    )
    return report


@lru_cache(maxsize=1)
def demo_reports():
    base = examples.packet()
    shared = analyze(base)
    more = []
    for amount, loss in ((0.25, 0.99), (1, 0.99), (1.45, 0.72)):
        spec = examples.station(amount, loss)
        more.append(analyze(dict(origin="synthetic", station=spec)))
    return [shared, *more]


def benchmarks():
    return json.loads((ROOT / "reports/works-reader.json").read_text())
