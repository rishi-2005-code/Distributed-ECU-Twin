"""Cycle-synchronous recorder, comparative electrical localization and thermal observer."""

from itertools import groupby

import numpy as np

from . import finding, items, number, series, whole


def record(spec):
    hz = number(spec["hz"], 45, 65)
    width = whole(spec["samples_per_cycle"], 82, 4096)
    phases = items(spec["va"], 10 * width, 200000)
    n = len(phases)
    if n % width:
        raise ValueError("Partial cycle")
    m = n // width
    data = np.array(
        [
            series(spec[key], n, -1e6, 1e6)
            for key in (
                "va",
                "vb",
                "vc",
                "ia",
                "ib",
                "ic",
                "bearing_a",
                "flux_mt",
                "pressure_bar",
            )
        ],
        dtype=float,
    ).reshape(9, m, width)
    wave = np.sqrt(np.mean(data**2, axis=2))
    tones = abs(np.fft.rfft(data[:3], axis=2))
    thd = np.divide(
        100 * np.linalg.norm(tones[:, :, 2:41], axis=2),
        tones[:, :, 1],
        where=tones[:, :, 1] > 1e-6,
        out=np.zeros((3, m)),
    )
    nominal = number(spec["nominal_v"], 1, 1e5)
    volt = wave[:3] / nominal
    amps = wave[3:6].max(axis=0)
    star = series(spec["star"], m, 0, 1)
    delta = series(spec["delta"], m, 0, 1)
    if not set(star + delta) <= {0, 1}:
        raise ValueError("Expected digital contact feedback")
    events = []

    def detect(kind, condition):
        for present, it in groupby(range(m), key=lambda i: bool(condition[i])):
            if present:
                run = list(it)
                events.append(
                    dict(
                        kind=kind,
                        start_ms=1000 * run[0] / hz,
                        duration_ms=1000 * len(run) / hz,
                    )
                )

    detect("Interruption", (volt < 0.1).any(axis=0))
    detect("Sag", ((volt >= 0.1) & (volt < 0.9)).any(axis=0))
    detect("Swell", (volt > 1.1).any(axis=0))
    detect(
        "Voltage harmonics",
        ((thd > number(spec["thd_limit_pct"])) & (volt > 0.1)).any(axis=0),
    )
    detect("Start current", amps > number(spec["inrush_a"], 0.01))
    detect("Contact overlap", np.array(star) * delta)
    events.sort(key=lambda r: r["start_ms"])
    transitions = []
    for i in np.flatnonzero(np.diff([0] + delta) == 1):
        prior = np.flatnonzero(star[: i + 1])
        transitions.append(
            dict(
                at_ms=float(i) * 1000 / hz,
                gap_ms=float(i - prior[-1] - 1) * 1000 / hz if prior.size else None,
                peak_a=float(amps[i : i + 3].max()),
            )
        )
    findings = []
    if any(x["kind"] == "Contact overlap" for x in events):
        findings.append(
            finding(
                "Starter",
                "Overlapping feedback",
                sum(a * b for a, b in zip(star, delta, strict=True)),
                "cycles",
                "Independently verify contact records and interlocking",
            )
        )
    jump = float(abs(np.diff(data[8].ravel())).max())
    if jump > number(spec["jump_bar"]):
        findings.append(
            finding(
                "Pipe",
                "Pressure step",
                jump,
                "bar/sample",
                "Correlate valve and check-valve events with possible water hammer",
            )
        )
    flux = data[7].ravel()
    spectrum = abs(np.fft.rfft(flux - flux.mean()))
    freq = float(np.argmax(spectrum)) * hz / m if spectrum.max() > 1e-6 else None
    if wave[6].max() > number(spec["bearing_limit_a"]):
        findings.append(
            finding(
                "Bearing",
                "Band-limited shaft current",
                wave[6].max(),
                "A RMS",
                "Review probe bandwidth and shaft grounding records",
            )
        )
    if freq and abs(freq - hz) > hz / m:
        findings.append(
            finding(
                "Motor",
                "Flux peak away from supply",
                freq,
                "Hz",
                "Check sensor orientation and drive frequency",
            )
        )
    return dict(
        events=events,
        transitions=transitions,
        peak_rms_a=float(amps.max()),
        crest_a=float(abs(data[3:6]).max()),
        voltage_min_pu=volt.min(axis=0).tolist(),
        current_a=amps.tolist(),
        peak_voltage_thd_pct=float(thd[volt > 0.1].max(initial=0)),
        bearing_rms_a=float(wave[6].max()),
        flux_peak_hz=freq,
        sample_hz=hz * width,
        max_step_bar=jump,
        alerts=findings,
    )


def observer(spec):
    """RC hot-spot screening, speed-normalized unloaded coastdown and IR history."""
    w = number(spec["initial_c"], -50, 250)
    tau = number(spec["tau_s"], 1, 1e7)
    rc = number(spec["resistance_k_kw"], 0.001, 1e4)
    ref = number(spec["reference_c"], 0, 250)
    double = number(spec["doubling_c"], 3, 40)
    history = []
    equiv = 0
    for row in items(spec["load"]):
        t = number(row["seconds"], 0.01, 3600)
        eta = number(row["shaft_eff"], 0.01, 1)
        kw = number(row["kw"], 0, 1e6)
        omega = number(row["rpm"], 0, 1e6) * np.pi / 30
        target = number(row["ambient_c"], -50, 150) + rc * kw * (1 - eta)
        # Integrate the model over the interval, retaining the initial transient.
        temp = target + (w - target) * np.exp(-np.linspace(0, t, 65) / tau)
        if temp.max() > 350:
            raise ValueError("Thermal model outside valid range")
        f = np.exp2((temp - ref) / double)
        equiv += float((f[1:] + f[:-1]).mean()) * t / 7200
        w = float(temp[-1])
        history.append(
            dict(winding_c=w, shaft_nm=kw * 1000 * eta / omega if omega else None)
        )
    decay = items(spec["coast_rpm"], 5)
    rate = number(spec["coast_interval_s"], 0.001, 600)
    v = np.array(series(decay, len(decay), 0, 1e6)) * np.pi / 30
    if np.max(np.diff(v)) >= 0:
        raise ValueError("Need declining unloaded speed")
    x = np.stack([np.ones(len(v) - 1), (v[:-1] + v[1:]) / 2], axis=1)
    from scipy.optimize import nnls

    friction, res = nnls(
        x, -number(spec["inertia_kgm2"], 0.000001, 1e6) * np.diff(v) / rate
    )
    readings = items(spec["ir"], 2, 250)
    ir = [number(a["corrected_mohm"], 0.001, 1e10) for a in readings]
    if min(np.diff([number(a["day"]) for a in readings])) <= 0:
        raise ValueError("Order resistance tests by day")
    change = 100 * (ir[-1] / ir[0] - 1)
    alerts = []
    if change < -25:
        alerts.append(
            finding(
                "Motor",
                "Comparable insulation resistance change",
                change,
                "%",
                "Review temperature correction, humidity and test procedure",
            )
        )
    # Boundary ratio after each transfer versus its expected value, all per unit.
    previous = 1
    for component, reading in zip(
        ("Supply", "Drive", "Cable"), series(spec["boundary_pu"], 3, 0, 2), strict=True
    ):
        if previous < 0.1:
            break
        ratio = reading / previous
        if abs(1 - ratio) > 0.08:
            alerts.append(
                finding(
                    component,
                    "Abnormal voltage transfer",
                    ratio,
                    "pu",
                    "Confirm synchronized power measurements and setpoint normalization",
                )
            )
        previous = reading
    return dict(
        history=history,
        equivalent_hot_h=equiv,
        ir_change_pct=change,
        coulomb_nm=float(friction[0]),
        viscous_nms=float(friction[1]),
        coast_residual_nm=float(res),
        alerts=alerts,
    )
