"""Reproducible synthetic fixtures. Never substitute for missing site measurements."""

import numpy as np


def station(rain=1, loss=0.72):
    initial = 35
    spec = dict(
        interval_s=60,
        initial_m3=initial,
        storage_m3=80,
        shutoff_m=[28, 26],
        curve_k=[0.007, 0.008],
        bep_m3h=[46, 41],
        peak_wire_eff=[0.73, 0.69],
        npshr_m=[3.2, 3],
        noise_m3h=1.2,
        vibration_limit_mg=550,
        sediment=[dict(day=0, mm=20), dict(day=30, mm=44)],
        cleaning_mm=40,
        target_m3h=40,
        evaluation_head_m=12,
        weather=dict(
            rain_mm=[
                x * rain
                for x in [0, 1, 4, 11, 17, 20, 15, 11, 6, 4, 3, 2, 0, 0, 0, 0, 0, 0]
            ],
            area_m2=6200,
            runoff=0.65,
            carry=0.32,
            initial_runoff_m3=0,
            base_m3h=34,
            rain_sigma=0.22,
            max_derating=0.1,
            seed=8043,
        ),
    )
    rows = []
    volume = initial
    for i, speed in enumerate(
        [
            [0, 1],
            [1, 0],
            [0.9, 0.8],
            [0.8, 1],
            [1, 0.85],
            [0.9, 0],
            [0, 0.9],
            [0.92, 0.93],
        ]
        * 3
    ):
        head = 12 + np.sin(i) * 0.5
        a, b = speed
        q = (max(0, 28 * a * a - head) / 0.007) ** 0.5 + (1 if i < 12 else loss) * (
            max(0, 26 * b * b - head) / 0.008
        ) ** 0.5
        volume += (47 - q - 0.17 * np.sin(i * 5)) / 60
        rows.append(
            dict(
                end_s=(i + 1) * 60,
                wet_m3=float(volume),
                inlet_m3h=47,
                head_m=float(head),
                input_kw=float(0.002725 * q * head / 0.68),
                downstream_m3h=float(q - 0.1),
                command_pu=speed,
                speed_pu=speed,
                npsha_m=2 if i == 17 else 5,
                vibration_mg=655 if i == 17 else 220,
            )
        )
    return dict(**spec, intervals=rows)


def recorder():
    n = 24
    samples = 96
    k = np.arange(n * samples)
    t = 2 * np.pi * k / samples
    cycle = k // samples
    volts = np.select([cycle == 3, cycle == 10, cycle == 17], [0.72, 1.17, 0], 1.0)
    amps = np.select(
        [cycle < 4, (cycle >= 7) & (cycle < 9), cycle == 9, cycle == 17],
        [46, 0, 32, 0],
        9,
    )
    s = dict(
        hz=50,
        samples_per_cycle=samples,
        nominal_v=230,
        inrush_a=25,
        thd_limit_pct=5,
        bearing_limit_a=0.1,
        jump_bar=1,
        star=[1] * 7 + [0] * 17,
        delta=[0] * 9 + [1] * 15,
    )
    for j, key in enumerate("abc"):
        theta = t - j * 2 * np.pi / 3
        s["v" + key] = (
            (325.27 * volts * (np.sin(theta) + 0.08 * np.sin(theta * 5) * (cycle > 19)))
            .round(5)
            .tolist()
        )
        s["i" + key] = (amps * 1.4142 * np.sin(theta - 0.24)).round(5).tolist()
    return dict(
        **s,
        flux_mt=(0.2 * np.sin(t)).round(6).tolist(),
        bearing_a=(0.18 * np.sin(t * 2)).round(6).tolist(),
        pressure_bar=np.where(k == 1080, 6, 3).tolist(),
    )


def motor():
    return dict(
        initial_c=30,
        tau_s=1500,
        resistance_k_kw=63,
        reference_c=100,
        doubling_c=10,
        load=[
            dict(seconds=600, ambient_c=30, kw=k, shaft_eff=0.86, rpm=1460)
            for k in [3, 4, 6, 7, 7, 7, 6, 4, 3, 3]
        ],
        coast_rpm=[1400, 1285, 1176, 1074, 979, 889],
        coast_interval_s=0.5,
        inertia_kgm2=0.16,
        ir=[dict(day=0, corrected_mohm=200), dict(day=90, corrected_mohm=132)],
        boundary_pu=[1, 0.99, 0.88],
    )


def life():
    return dict(
        components=[
            dict(
                id=name,
                age_h=2000,
                peers=[
                    dict(hours=2000 + scale * j, failed=j not in (5, 10))
                    for j in range(1, 11)
                ],
            )
            for name, scale in [("P-001", 610), ("P-002", 430), ("Supply", 930)]
        ],
        required=[["P-001", "P-002"], ["Supply"]],
    )


def portfolio():
    def row(name, cost, f):
        return dict(
            asset=name,
            inr_per_h=cost,
            defer=dict(failures_per_year=f, outage_h=14, annual_inr=54500),
            repair=dict(
                failures_per_year=f * 0.6, outage_h=10, annual_inr=48000, price=55000
            ),
            replace=dict(
                failures_per_year=0.07, outage_h=9, annual_inr=39000, price=125000
            ),
        )

    return dict(
        discount=0.1,
        budgets_inr=[185000, 95000, 65000],
        assets=[
            row("P-001", 6300, 1.6),
            row("P-002", 880, 0.65),
            row("Blower", 6600, 1.3),
            row("Cutter", 4100, 1.35),
        ],
    )


def service():
    return dict(
        as_of_day=100,
        jobs=[
            dict(
                asset=a,
                fault="bearing",
                id=str(j),
                opened=day,
                closed=day + 2,
                vendor=v,
                cost=23000 + j * 800,
            )
            for j, (a, day, v) in enumerate(
                [
                    ("P-001", 1, "A"),
                    ("P-001", 18, "B"),
                    ("P-002", 16, "B"),
                    ("P-002", 94, "A"),
                ]
            )
        ],
    )


def timing():
    return dict(
        tasks={"sample": dict(period_us=10000, deadline_us=1600)},
        events=[
            dict(
                task="sample",
                release_us=i * 10000 + i % 3,
                start_us=i * 10000 + 85,
                end_us=i * 10000 + (1980 if i == 14 else 730),
            )
            for i in range(30)
        ],
    )


def capture():
    return dict(
        master="GM1",
        max_offset_ns=500,
        max_skew_ns=200,
        frames=[
            dict(
                protocol=p,
                good=True,
                locked=True,
                master="GM1",
                offset_ns=10,
                local_ns=10**9 + 20 * j,
                hex=v,
                length=2,
                channels=[dict(tag=k, format="u16", at=0)],
            )
            for j, (p, k, v) in enumerate(
                [
                    ("EtherCAT", "rpm", "b405"),
                    ("PROFINET", "temp_c", "003d"),
                    ("EtherNet/IP", "vibration_mg", "f401"),
                ]
            )
        ],
    )


def packet():
    return dict(
        origin="synthetic",
        station=station(),
        recorder=recorder(),
        motor=motor(),
        life=life(),
        portfolio=portfolio(),
        service=service(),
        timing=timing(),
        capture=capture(),
    )
