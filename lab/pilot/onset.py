"""Sequential detection on matched reference minutes. No administrative fault bits."""

import csv

import numpy as np

FIELDS = (
    "wet",
    "buffer",
    "screen",
    "in_m3h",
    "pump_m3h",
    "cut_m3h",
    "out_m3h",
    "kw",
    "quality",
    "levels",
)
# Engineering tolerances for the demo line, in the original units.
LIMIT = np.array([0.65, 0.4, 0.35, 2, 6, 7, 7, 2, 0.08, 1])


def stream(path):
    with path.open(newline="") as f:
        reader = csv.DictReader(f)
        if not set(("minute", *FIELDS)) <= set(reader.fieldnames or []):
            raise ValueError("Missing line telemetry columns")
        previous = None
        for row in reader:
            try:
                t = float(row["minute"])
                values = np.array([float(row[k]) for k in FIELDS])
            except (TypeError, ValueError) as exc:
                raise ValueError("Incomplete or nonnumeric interval") from exc
            if not t.is_integer() or not 0 <= t < 1440:
                raise ValueError("Expected a whole minute within the day")
            if previous is not None and t != previous + 1:
                raise ValueError("Non-contiguous observation time")
            if (
                not np.isfinite(values).all()
                or np.any(values[:9] < 0)
                or np.any(values[:3] > [20, 8, 4])
                or values[8] > 1
                or values[9] not in range(-1, 16)
            ):
                raise ValueError("Invalid plant signal")
            previous = int(t)
            yield previous, values


def detect(path, reference):
    """Find the first persistent departure. Never inspect future measurements to pick onset."""
    consecutive = 0
    seen = 0
    for pair in zip(stream(path), stream(reference), strict=True):
        (t, x), (rt, normal) = pair
        if rt != t:
            raise ValueError("Reference and observation minutes must match")
        z = np.abs(x - normal) / LIMIT
        # A shift in a valid switch pattern alone is not a level fault.
        z[-1] = float(x[-1] not in (0, 1, 3, 7, 15))
        if z.max() >= 1:
            if not consecutive:
                start = t
                reason = FIELDS[int(z.argmax())]
            consecutive += 1
        else:
            consecutive = 0
        seen += 1
        if consecutive == 3:
            return dict(
                onset=start, detected_at=t, first_signal=reason, prior_minutes=seen - 3
            )
    if seen < 16:
        raise ValueError("Need at least sixteen aligned minutes")
    return dict(onset=None, detected_at=None, first_signal=None, observed=seen)


def cascade(rows, response_min=45):
    """Storage balance under the last eight minutes' mean rates, including downstream blocking."""
    x = np.asarray(rows)[-8:]
    if x.shape != (8, 10) or not np.isfinite(x).all():
        raise ValueError("Need eight valid stage measurements")
    wet, buffer, screen = x[-1, :3]
    inlet, pump, cut, out = x[:, 3:7].mean(0) / 60
    marks = {}
    spill = 0.0
    for minute in range(1, 241):
        wet += inlet
        if wet > 20 + 1e-8:
            marks.setdefault("Overflow", minute)
            spill += wet - 20
        wet = min(wet, 20)
        p = min(pump, wet, 8 - buffer)
        wet -= p
        buffer += p
        c = min(cut, buffer, 4 - screen)
        buffer -= c
        screen += c
        screen -= min(screen, out)
        for stage, hit in (
            ("Screen high", screen >= 3.6),
            ("Buffer high", buffer >= 7.44),
            ("Wet well high", wet >= 18),
        ):
            if hit:
                marks.setdefault(stage, minute)
    return dict(
        minutes_to_event=marks,
        spill_m3=round(float(spill), 3),
        horizon_min=240,
        response_margin_min=marks["Overflow"] - response_min
        if "Overflow" in marks
        else None,
        assumption="Fixed demo capacities. Recent average transfers persist subject to available storage. No recovery, safety or control decision.",
    )
