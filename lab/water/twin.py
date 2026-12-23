"""A small closed-loop demonstrator. All parameters are illustrative."""

from functools import lru_cache
from math import exp, pi, sqrt

from .model import study

MODES = ["Healthy", "Restriction", "Impeller wear", "Bearing drag", "Combined"]
SPEEDS = [70, 85, 100]
RATED = 2900


def curve():
    return dict(
        rated_rpm=RATED,
        idle_kw=0.005,
        healthy_m3h=1.2,
        min_speed=0.65,
        max_speed=1.01,
        power_error_kw=0.0005,
        map=[
            dict(rpm=RATED, kw=round(0.021 + 0.018 * q, 6), flow_m3h=q)
            for q in (0.3, 0.7, 1.2, 1.6, 2)
        ],
    )


def frame(speed, mode):
    if mode not in MODES or speed not in SPEEDS:
        raise ValueError("Unsupported scenario")
    u = speed / 100
    case = 25
    trace = []
    for i in range(61):
        t = 30 * i
        fault = 1 - exp(-max(0, t - 300) / 100)
        restrict = fault if mode in ("Restriction", "Combined") else 0
        drag = fault if mode in ("Bearing drag", "Combined") else 0
        wear = fault if mode == "Impeller wear" else 0
        # Matched head on a closed loop, effective pump and system resistance.
        k = (4 / 1.2**2) * (1 + 2.6 * restrict)
        q = sqrt(7 * (1 - 0.55 * wear) * u**2 / (3 / 1.2**2 + k))
        head = k * q * q
        hyd = 9.80665 * head * q / 3600
        friction = 0.016 * drag * u**2
        kw = 0.005 + u**3 * (0.016 + 0.018 * q / u) + friction
        shaft = (kw - 0.005) * 0.78
        torque = shaft * 1000 / (2 * pi * RATED * u / 60)
        heat = 1000 * (kw - shaft + friction * 0.65)
        if i:
            case += (25 + heat * 1.55 - case) * (1 - exp(-30 / 410))
        trace.append(
            dict(
                seconds=t,
                rpm=round(RATED * u),
                kw=round(kw, 6),
                head_m=round(head, 4),
                flow_m3h=round(q, 4),
                case_c=round(case, 2),
                vibration_mg=round(u * (38 + wear * 48 + drag * 95), 1),
                hydraulic_w=round(hyd * 1000, 3),
                torque_nm=round(torque, 5),
            )
        )
    return trace


def packet(speed=100, mode="Restriction"):
    x = frame(speed, mode)[-1]

    def duty(r, h):
        return dict(
            hours=h,
            rpm=r["rpm"],
            load_n=round(45 + 800 * r["torque_nm"] + 0.36 * r["vibration_mg"], 3),
            winding_c=r["case_c"] + 22,
        )

    normal = frame(speed, "Healthy")[-1]
    return dict(
        measurement=x,
        baseline=normal,
        calibration=curve(),
        life=dict(
            spec=dict(
                dynamic_rating_n=2900,
                insulation_hours=28000,
                ref_c=80,
                bearing="ball",
                load_error_pct=12,
                winding_error_c=5,
                bearing_used=0.18,
                winding_used=0.24,
                horizon_h=200000,
            ),
            history=[duty(normal, 5200), duty(x, 120)],
            future=[duty(x, 8)],
        ),
    )


@lru_cache(maxsize=1)
def library():
    return [
        dict(speed=s, mode=m, trace=frame(s, m), result=study(packet(s, m)))
        for s in SPEEDS
        for m in MODES
    ]
