"""Read-only studies of equipment and plant behaviour."""

from functools import lru_cache

from .. import line
from ..data import simulate
from ..fleet.analysis import number
from . import graph
from .calibrate import identify
from .energy import dispatch, options

POLICIES = (*line.POLICIES, "Q-learning", "Predictive control")


def forecast(case, asof, spread):
    raw = graph.run(
        "risk", " ".join(map(str, (*case, asof, spread))) + "\n"
    ).splitlines()
    before, *levels = map(float, raw[0].split())
    events = [(int(t), float(q)) for t, q in (s.split() for s in raw[1:-1])]
    ordered = sorted(t if t >= 0 else 1440 for t, _ in events)
    last, first, windows = map(int, raw[-1].split())

    def time(t):
        return t if 0 <= t < 1440 else None

    return dict(
        asof=asof,
        previous=time(before),
        volumes=levels,
        nominal=time(events[20][0]),
        low=time(ordered[2]),
        median=time(ordered[20]),
        high=time(ordered[38]),
        spill_count=sum(t >= 0 for t, _ in events),
        trials=len(events),
        last_clear=time(last) if windows == 1 else None,
        first_failed=time(first),
        windows=windows,
        minutes_left=events[20][0] - asof if events[20][0] >= asof else None,
    )


def strategies(case):
    txt = " ".join(map(str, (*case, *graph.weights()["policy"]))) + "\n"
    plans = []
    for name, row in zip(POLICIES, graph.run("compare", txt).splitlines(), strict=True):
        cost, kwh, starts, spill, output, *steps = map(float, row.split())
        plans.append(
            dict(
                name=name,
                energy=round(kwh, 3),
                cost=round(cost, 2),
                starts=int(starts),
                spill=round(spill, 4),
                accepted=round(output, 4),
                peak_blocks=list(map(int, steps)),
            )
        )
    for p in plans:
        p["eligible"] = (
            p["spill"] <= plans[0]["spill"] and p["accepted"] >= plans[0]["accepted"]
        )
    return plans


def history(data, start):
    # Approximate surface heating, shaft vibration proxy and four individual drives.
    temp = [25.0] * 4
    out = []
    for row in data:
        t = int(row["minute"])
        mask = int(row["demand"])
        amps = [1 if mask & (1 << i) else 0 for i in range(4)]
        temp = [
            25 + (v - 25) * 0.965 + on * (1.25 if i < 2 else 1.05)
            for i, (on, v) in enumerate(zip(amps, temp))
        ]
        if t < start - 8:
            continue
        out.append(
            [
                t,
                *[
                    round(row[k], 3)
                    for k in ("wet", "buffer", "screen", "out_m3h", "kw")
                ],
                mask,
                *[round(z, 2) for z in temp],
                int(row["alarm"]),
                int(row["levels"]),
                int(row["disabled"]),
            ]
        )
    return out


@lru_cache(maxsize=3)
def motor(name):
    if name not in ("healthy", "drag", "winding"):
        raise ValueError("Invalid DC case")
    return identify(simulate(name))


def study(
    mask=16,
    start=480,
    duration=300,
    inflow=9.4,
    policy=0,
    spread=0.1,
    pv=8,
    capacity=16,
    dc="drag",
    repair=15000,
    replacement=82000,
    loss_hour=7200,
    seed=0,
):
    if (
        type(start) is not int
        or not 8 <= start <= 1372
        or type(duration) is not int
        or not 8 <= duration <= 1440 - start
    ):
        raise ValueError(
            "Allow eight observed minutes and complete the fault within the day"
        )
    number(spread, 0, 0.5)
    number(inflow, 0.1, 35)
    case = (mask, start, duration, inflow, seed, policy)
    data = line.rows(mask, start, duration, inflow, policy, seed)
    risk = forecast(case, start + 8, spread)
    diagnosis = graph.diagnose(graph.batch([case])[0])
    diagnosis["outside_training"] = mask not in graph.MASKS or not 6 <= inflow <= 13
    power = dispatch(data, pv, capacity)
    outcome = line.summary(data)
    return dict(
        source="Synthetic, advisory only",
        config=dict(
            mask=mask,
            start=start,
            duration=duration,
            inflow=inflow,
            policy=policy,
            spread=spread,
            pv=pv,
            capacity=capacity,
            dc=dc,
            repair=repair,
            replacement=replacement,
            loss_hour=loss_hour,
            seed=seed,
        ),
        risk=risk,
        diagnosis=diagnosis,
        strategies=strategies(case),
        energy=power,
        economics=options(365 * outcome["energy_kwh"], repair, replacement, loss_hour),
        motor=motor(dc),
        outcome=outcome,
        frames=history(data, start),
    )


def sweep():
    """Repeat the duration study without assuming spill is monotonic."""
    comparisons = []
    for inlet in (8, 9, 9.4, 10, 11, 12):
        for i, policy in enumerate(line.POLICIES):
            payload = f"16 480 360 {inlet} 0 {i}\n"
            rows = [s.split() for s in graph.run("sweep", payload).splitlines()]
            if len(rows) != 360:
                raise ValueError("Incomplete duration replay")
            spills = [int(d) for d, t, _ in rows if int(t) >= 0]
            dry = [int(d) for d, t, _ in rows if int(t) < 0]
            comparisons.append(
                dict(
                    inflow=inlet,
                    policy=policy,
                    shortest_spill_min=min(spills, default=None),
                    longest_without_spill_min=max(dry, default=None),
                    spilling_runs=len(spills),
                    spill_180=round(float(rows[179][2]), 4),
                    spill_300=round(float(rows[299][2]), 4),
                )
            )
    return dict(
        scope="Simulated 08:00 conveyor jam, 1 to 360 minutes",
        runs=len(comparisons) * 360,
        results=comparisons,
    )
