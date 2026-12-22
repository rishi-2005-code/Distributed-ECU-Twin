"""Conditional reliability of required groups of redundant machines."""

import math

import numpy as np

from ..fleet.store import code
from . import flag, items, number


def system(spec):
    survival = {}
    used = set()
    timeline = {0}
    for r in items(spec["components"], 1, 40):
        k = code(r["id"])
        if k in survival:
            raise ValueError("Duplicate unit")
        age = number(r["age_h"])
        obs = items(r["peers"], 3, 500)
        pairs = sorted(
            (number(x["hours"], 0.01, 1e8) - age, flag(x["failed"])) for x in obs
        )
        pairs = [x for x in pairs if x[0] > 0]
        if len(pairs) < 3:
            raise ValueError("Insufficient follow-up at current age")
        t = [0]
        p = [1.0]
        at_risk = len(pairs)
        from itertools import groupby

        for end, group in groupby(pairs, key=lambda x: x[0]):
            data = list(group)
            t.append(end)
            p.append(p[-1] * (1 - sum(failed for _, failed in data) / at_risk))
            at_risk -= len(data)
            timeline.add(end)
        survival[k] = (t, p)
    groups = items(spec["required"], 1, 40)
    support = min(t[-1] for t, _ in survival.values())
    times = np.array(sorted(x for x in timeline if x <= support))
    total = np.ones(len(times))
    for group in groups:
        fail = np.ones(len(times))
        for key in items(group, 1, 40):
            k = code(key)
            if k in used or k not in survival:
                raise ValueError("Specify every unit exactly once")
            used.add(k)
            t, p = survival[k]
            fail *= 1 - np.array(p)[np.searchsorted(t, times, side="right") - 1]
        total *= 1 - fail
    if used != set(survival):
        raise ValueError("Unmapped component")
    return dict(
        support_h=support,
        median_h=float(times[total <= 0.5][0]) if any(total <= 0.5) else None,
        restricted_mean_h=float(np.diff(times) @ total[:-1]),
        timeline=dict(hours=times.tolist(), survival=total.tolist()),
        assumptions="Independent unit lifetimes conditional on age. Model shared services as separate required groups. No extrapolation.",
    )


def relative_interval(durations, target=0.9):
    """Compare a multiplicative duration band with the additive baseline."""
    number(target, 0.5, 0.999)
    names = sorted(durations)
    if len(names) != 15 or any(number(durations[k], 6, 1e8) <= 5 for k in names):
        raise ValueError("Expected 15 measured durations in minutes")
    calibration = [k for k in names if k[-1] in "234"]
    test = [k for k in names if k[-1] == "5"]

    def ref(k):
        return durations[k[:-1] + "1"]

    scores = sorted(abs(math.log(durations[k] / ref(k))) for k in calibration)
    rank = math.ceil(target * (len(scores) + 1))
    if rank > len(scores) or len(test) != 3:
        raise ValueError("Insufficient independent machines")
    factor = math.exp(scores[rank - 1])
    hold = []
    for k in test:
        end = durations[k]
        lo, hi = ref(k) / factor, ref(k) * factor
        t = np.arange(5, end)
        hold.append(
            dict(
                id=k,
                covered=bool(lo - 1e-8 <= end <= hi + 1e-8),
                mean_width_h=float(
                    np.mean(np.maximum(0, hi - t) - np.maximum(0, lo - t)) / 60
                ),
            )
        )
    return dict(
        test=hold,
        factor=factor,
        covered=sum(x["covered"] for x in hold),
        width_h=sum(x["mean_width_h"] for x in hold) / len(hold),
        scope="Exploratory log-duration alternative on the same split. No field guarantee.",
    )
