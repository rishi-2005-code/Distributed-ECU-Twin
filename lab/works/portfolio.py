"""Budgeted multi-year choices and repeat-work analysis."""

from collections import defaultdict

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from ..fleet.store import code
from . import items, number, whole


def optimize(spec):
    budgets = [whole(v, 0, 10**10) for v in items(spec["budgets_inr"], 1, 10)]
    years = len(budgets)
    rate = number(spec["discount"], 0, 1)
    assets = items(spec["assets"], 1, 60)
    seen = set()
    options = []
    constraints = []
    base = 0
    for j, r in enumerate(assets):
        key = code(r["asset"])
        if key in seen:
            raise ValueError("Duplicate asset")
        seen.add(key)
        loss = number(r["inr_per_h"], 0, 1e7)
        for kind in ("defer", "repair", "replace"):
            data = r[kind]
            price = 0 if kind == "defer" else whole(data["price"], 0, 10**10)
            expected = number(data["failures_per_year"], 0, 366) * number(
                data["outage_h"], 0, 8760
            )
            if expected > 8760:
                raise ValueError("More than one year of expected lost output")
            recurring = number(data["annual_inr"], 0, 1e10)
            if kind == "defer":
                old = expected, recurring
            for start in [0] if kind == "defer" else range(years):
                cost = price / (1 + rate) ** start
                downtime = []
                vec = np.zeros(years + len(assets))
                vec[years + j] = 1
                vec[start] = price
                for y in range(years):
                    t, c = (expected, recurring) if y >= start else old
                    downtime.append(t)
                    cost += (t * loss + c) / (1 + rate) ** (y + 1)
                if kind == "defer":
                    base += cost
                options.append(
                    dict(
                        asset=key,
                        action=kind,
                        year=None if kind == "defer" else start + 1,
                        capex_inr=price,
                        lost_h=downtime,
                        discounted_inr=cost,
                        production_loss_inr=sum(downtime) * loss,
                    )
                )
                constraints.append(vec)
    matrix = np.stack(constraints).T
    n = len(options)
    lim = [1] * len(assets)
    result = milp(
        c=[x["discounted_inr"] for x in options],
        integrality=np.ones(n),
        bounds=Bounds(0, 1),
        constraints=LinearConstraint(matrix, [0] * years + lim, budgets + lim),
        options={"time_limit": 4.0, "mip_rel_gap": 0.0},
    )
    if not result.success:
        raise ValueError("No verified optimum in solving time")
    selected = [r for r, v in zip(options, result.x, strict=True) if v > 0.5]
    used = [
        sum(r["capex_inr"] for r in selected if r["year"] == y + 1)
        for y in range(years)
    ]
    if (
        len({r["asset"] for r in selected}) != len(assets)
        or len(selected) != len(assets)
        or any(a > b for a, b in zip(used, budgets, strict=True))
    ):
        raise ValueError("Invalid budget solution")
    cost = sum(r["discounted_inr"] for r in selected)
    return dict(
        budgets=budgets,
        spent=used,
        plan=selected,
        defer_inr=base,
        cost_inr=cost,
        difference_inr=base - cost,
        options=options,
        scope="Input assumptions only. No purchase or verified savings.",
    )


def vendors(spec):
    end = whole(spec["as_of_day"], 0, 10**7)
    groups = defaultdict(list)
    seen = set()
    for r in items(spec["jobs"], 0, 2000):
        key = code(r["id"])
        if key in seen:
            raise ValueError("Duplicate repair")
        seen.add(key)
        start = whole(r["opened"], 0, end)
        finish = whole(r["closed"], start, end)
        groups[(code(r["asset"]), code(r["fault"]))].append(
            (start, finish, code(r["vendor"]), number(r["cost"]))
        )
    out = defaultdict(lambda: dict(repairs=0, assessed=0, repeat_30d=0, cost=0, days=0))
    for history in groups.values():
        history.sort()
        for i, (start, finish, name, cost) in enumerate(history):
            r = out[name]
            r["repairs"] += 1
            r["cost"] += cost
            r["days"] += finish - start
            nxt = history[i + 1][0] if i + 1 < len(history) else None
            if nxt is not None and nxt < finish:
                raise ValueError("Overlapping same-fault jobs")
            if finish + 30 <= end:
                r["assessed"] += 1
                r["repeat_30d"] += int(nxt is not None and nxt - finish <= 30)
    return [
        dict(
            vendor=k,
            **r,
            mean_days=r["days"] / r["repairs"],
            repeat_fraction=r["repeat_30d"] / r["assessed"] if r["assessed"] else None,
        )
        for k, r in sorted(out.items())
    ]
