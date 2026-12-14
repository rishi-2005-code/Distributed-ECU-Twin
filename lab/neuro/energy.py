"""Minute-resolution, AC-coupled solar, battery and grid accounting."""

import math

from ..fleet.analysis import number


def dispatch(rows, pv_kw=8, capacity=16):
    number(pv_kw, 0, 500)
    number(capacity, 0, 2000)
    # Fixed 6 kW inverter/charger, 95% each direction, 10–90% usable window.
    stored = initial = capacity * 0.5
    totals = dict(
        load=0.0,
        solar=0.0,
        grid=0.0,
        curtailed=0.0,
        loss=0.0,
        charge=0.0,
        discharge=0.0,
        cost=0.0,
        baseline=0.0,
    )
    trace = []
    for r in rows:
        t = int(r["minute"])
        load = number(r["kw"], 0, 500)
        peak = bool(r["peak"])
        tariff = 12 if peak else 6
        irradiance = (
            max(0, math.sin(math.pi * (t - 360) / 720)) if 360 <= t <= 1080 else 0
        )
        # PV DC converter and solar inverter. Charge from AC surplus only.
        dc = pv_kw * irradiance
        solar = dc * 0.97 * 0.96
        charge = max(0, min(6, solar - load, (capacity * 0.9 - stored) * 60 / 0.95))
        delivered = (
            max(0, min(6, load - solar, (stored - capacity * 0.1) * 60 * 0.95))
            if peak
            else 0
        )
        grid = max(0, load - solar - delivered)
        curtailed = max(0, solar - load - charge)
        stored += (charge * 0.95 - delivered / 0.95) / 60
        loss = dc - solar + charge * 0.05 + delivered * (1 / 0.95 - 1)
        for k, x in dict(
            load=load,
            solar=dc,
            grid=grid,
            curtailed=curtailed,
            loss=loss,
            charge=charge,
            discharge=delivered,
            cost=grid * tariff,
            baseline=load * tariff,
        ).items():
            totals[k] += x / 60
        if t % 15 == 14:
            trace.append(
                [
                    t,
                    *[
                        round(q, 5)
                        for q in (load, solar, grid, stored, charge, delivered)
                    ],
                ]
            )
    gap = (
        totals["grid"]
        + totals["solar"]
        + initial
        - stored
        - sum(totals[k] for k in ("load", "curtailed", "loss"))
    )
    if abs(gap) > 1.0e-7:
        raise ValueError("Energy balance is inconsistent")
    # Value stored energy at a common off-peak recharge price.
    adjusted = totals["cost"] + 6 * (initial - stored) / 0.95
    return dict(
        **{k: round(v, 4) for k, v in totals.items()},
        initial_kwh=initial,
        final_kwh=round(stored, 5),
        capacity_kwh=capacity,
        adjusted_cost=round(adjusted, 2),
        balance_error=gap,
        trace=trace,
    )


def options(
    annual_kwh,
    repair=15000,
    replacement=82000,
    loss_hour=7200,
    downtime=3,
    tariff=8,
    discount=0.08,
    years=5,
):
    for v in (annual_kwh, repair, replacement, loss_hour, downtime, tariff):
        number(v, 0, 1e10)
    number(discount, 0, 1)
    if type(years) is not int or not 1 <= years <= 25:
        raise ValueError("Choose 1–25 years")
    factor = sum((1 + discount) ** -i for i in range(1, years + 1))
    rows = []
    # Event rates are assumptions for comparative analysis, independent of RUL.
    for name, capital, hours, rate, energy in [
        ("Defer", 0, 0, 0.65, 1),
        ("Repair", repair, downtime, 0.19, 0.94),
        ("Replace", replacement, 2 * downtime, 0.04, 0.81),
    ]:
        outage = hours * loss_hour
        running = annual_kwh * tariff * energy * factor
        incidents = rate * (repair + downtime * loss_hour) * factor
        rows.append(
            dict(
                option=name,
                capital=capital,
                planned_outage=round(outage, 2),
                event_rate=rate,
                energy_factor=energy,
                energy=round(running, 2),
                unplanned=round(incidents, 2),
                present_cost=round(capital + outage + running + incidents, 2),
            )
        )
    return sorted(rows, key=lambda x: x["present_cost"])
