"""Independent condition screening. Never changes a control output or a deployed model."""

import math

import numpy as np

from ..fleet.analysis import CHANNELS, number
from ..fleet.store import code, note


def learn(a):
    """Self-supervised masked-channel regression. Each sensor predicts the others."""
    mu = a.mean(0)
    scale = np.maximum(
        a.std(0),
        np.maximum([0.8, 1.5, 0.003, 0.00002], abs(mu) * [0.07, 0.05, 0.06, 0.06]),
    )
    x = (a - mu) / scale
    w = np.zeros((4, 4))
    for target in range(4):
        keep = np.arange(4) != target
        data = x[:, keep]
        w[keep, target] = np.linalg.solve(
            data.T @ data + np.eye(3), data.T @ x[:, target]
        )
    return dict(scale=scale.tolist(), weights=w.tolist())


def transfer(s, key, peer, mode):
    """Use a peer's normalized relationships, retaining target offsets and scales."""
    if key == peer or s.asset(peer)["family"] != s.asset(key)["family"]:
        raise ValueError("Use a different machine from the same family")
    src = s.model(peer, mode)
    dst = s.model(key, mode)
    if (
        not src
        or not dst
        or mode == "idle"
        or "mask" not in src
        or "mask" not in dst
        or src.get("donor")
        or dst.get("donor")
    ):
        raise ValueError("Both assets require active local baselines in the same band")
    src_w = np.array(src["mask"]["weights"])
    w = np.array(dst["mask"]["weights"])
    strength = min(0.5, src["n"] / (src["n"] + dst["n"]))
    dst["mask"]["weights"] = (strength * src_w + (1 - strength) * w).tolist()
    dst["donor"] = dict(
        asset=peer, version=src["version"], fraction=strength, local=dst.pop("version")
    )
    return s.propose(key, source="transfer", model=dst)


def diagnose(a, model):
    """Explain absolute residuals, abstain on unseen patterns and fuse nearby inspections."""
    x = a["reading"]
    result = a["condition"]
    if (
        a["stale"]
        or not x
        or x.get("flags")
        or result["state"] in ("Offline", "Check sensor", "Idle")
    ):
        return dict(state="Withheld", reason="Need current, valid operating data")
    if not model or not model.get("mask") or result.get("version") != model["version"]:
        return dict(
            state="Learning",
            reason="Awaiting observations under an approved local baseline",
        )
    scale = np.array(model["mask"]["scale"])
    w = np.array(model["mask"]["weights"])
    mu = np.array(model["mean"])
    valid = []
    for r in reversed(a["observations"]):
        if (
            r["result"].get("version") != model["version"]
            or r["x"]["flags"]
            or r["result"].get("transfer_from")
            or (
                valid
                and valid[-1]["t"] - r["t"]
                > 1.5 * a.get("expected_seconds", valid[-1]["x"]["seconds"])
            )
        ):
            break
        valid.append(r)
    if not valid:
        return dict(
            state="Withheld", reason="Operating band is outside the training data"
        )
    valid.reverse()
    obs = np.array([[r["x"][k] for k in CHANNELS] for r in valid])
    z = (obs - mu) / scale
    expected = mu + (z @ w) * scale
    errors = abs(obs - expected) / scale
    onset = None
    for r, e in zip(reversed(valid), reversed(errors)):
        if e.max() < 3:
            break
        onset = r["t"]
    repeated = len(valid) >= 2 and (errors[-2:].max(axis=1) >= 3).all()
    reasons = sorted(
        [
            dict(
                sensor=ch,
                observed=round(float(actual), 5),
                expected=round(float(est), 5),
                residual=round(float(error), 3),
            )
            for ch, actual, est, error in zip(
                CHANNELS, obs[-1], expected[-1], errors[-1]
            )
        ],
        key=lambda r: -r["residual"],
    )
    evidence = {}
    for row in a["evidence"]:
        if 0 <= a["last"] - row["t"] <= min(900, x["seconds"]):
            evidence.setdefault(row["kind"], row["metrics"]["review"])
    # Group correlated electrical channels to avoid counting them as independent votes.
    direct = np.minimum(errors[-1], abs(z[-1]))
    votes = {
        "motion": bool(direct[0] >= 3),
        "temperature": bool(direct[1] >= 3),
        "electrical": bool(direct[2:].max() >= 3),
    }
    for kind, review in evidence.items():
        name = {
            "sound": "acoustic",
            "thermal": "temperature",
            "current": "electrical",
            "vibration": "motion",
        }.get(kind, kind)
        votes[name] = bool(votes.get(name, False) or review)
    rank = result["causes"]
    shift = np.median(z[-12:], axis=0) if len(valid) >= 12 else None
    drift = (
        [] if shift is None else [k for k, v in zip(CHANNELS, shift) if abs(v) >= 1.5]
    )
    unknown = bool(
        (errors[-1].max() >= 8 and sum(votes.values()) < 2)
        or (any(votes.values()) and not rank)
        or (len(rank) > 1 and rank[0]["support"] <= 1.15 * rank[1]["support"])
    )
    state = (
        "Unclassified"
        if unknown
        else "Corroborated"
        if sum(votes.values()) >= 2
        else "Review"
        if any(votes.values()) or rank or drift
        else "Within baseline"
    )
    return dict(
        state=state,
        onset=onset if repeated else None,
        consecutive=len(valid),
        version=model["version"],
        donor=model.get("donor"),
        signals=reasons,
        modalities=votes,
        inspections=list(evidence),
        cause=None if unknown or not rank else rank[0]["label"],
        drift=drift,
        drift_assessed=shift is not None,
        reason="Inspect unfamiliar or overlapping signals"
        if unknown
        else "Review the current baseline"
        if drift
        else "Independent sensor groups are counted once",
    )


def profile(p):
    """Build a rated model from structured nameplate and manufacturer curve data."""
    spec = {
        k: number(p[k], 0.001, 1e6)
        for k in ("rated_kw", "rated_rpm", "rated_volts", "rated_amps")
    }
    spec.update({k: note(p[k], 90) for k in ("manufacturer", "model", "datasheet")})
    spec["serial"] = note(p["serial"], 90)
    spec["warranty_until"] = code(p["warranty_until"])
    from datetime import date

    date.fromisoformat(spec["warranty_until"])
    if (
        spec["rated_kw"] * 1000
        > math.sqrt(3) * spec["rated_volts"] * spec["rated_amps"]
    ):
        raise ValueError("Rated shaft output exceeds three-phase apparent input")
    curve = p.get("curve", [])
    if not isinstance(curve, list) or not 2 <= len(curve) <= 200:
        raise ValueError("Need 2–200 pump curve points")
    points = []
    for pair in curve:
        if not isinstance(pair, list) or len(pair) != 2:
            raise ValueError("Supply flow and head pairs")
        flow, head = map(number, pair)
        if points and (flow <= points[-1][0] or head > points[-1][1]):
            raise ValueError("Expected rising flow and non-increasing head")
        points.append([flow, head])
    return dict(**spec, curve=points)


def twin(spec, x):
    if not spec or not x or x.get("flags") or not x.get("rpm") or not x.get("flow_m3h"):
        return None
    f = x["rpm"] / spec["rated_rpm"]
    q = x["flow_m3h"] / f
    flows, heads = np.array(spec["curve"]).T
    if not 0.5 <= f <= 1.1 or not flows[0] <= q <= flows[-1]:
        return dict(status="Outside curve")
    head = float(np.interp(q, flows, heads)) * f * f
    hydraulic = x["flow_m3h"] * 9.80665 * x.get("head_m", 0) / 3600
    efficiency = hydraulic / x["kw"] if x["kw"] > 0 and "head_m" in x else None
    if efficiency is not None and efficiency > 1:
        return dict(status="Check sensors and units")
    return dict(
        status="Interpolated",
        head_m=round(head, 3),
        deviation_m=round(x["head_m"] - head, 3) if "head_m" in x else None,
        wire_to_water=efficiency,
        current_fraction=x["amps"] / spec["rated_amps"],
    )


def waste(a):
    """Flag review opportunities without attaching fabricated rupee amounts."""
    x = a["reading"]
    if not x or a["stale"] or x["flags"]:
        return []
    alerts = []
    for k, limit, sign, label in [
        ("pf", 0.85, -1, "Low power factor"),
        ("thd_pct", 8, 1, "Current harmonics"),
        ("voltage_imbalance_pct", 2, 1, "Voltage imbalance"),
        ("load_pct", 30, -1, "Review motor sizing"),
    ]:
        if k in x and x["rpm"] > 0 and sign * x[k] > sign * limit:
            alerts.append(label)
    if x["rpm"] < 1 and x["kw"] > 0.01:
        alerts.append("Idle power")
    if (
        x.get("flow_m3h")
        and a.get("target_kwh_m3")
        and x["kw"] / x["flow_m3h"] > a["target_kwh_m3"] * 1.1
    ):
        alerts.append("Specific energy above target")
    return alerts
