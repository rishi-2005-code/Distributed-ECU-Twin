"""Prospective observation windows and separately reviewed meter reconciliation."""

import asyncio
import json
import math
import time
from statistics import mean

from ..fleet.analysis import number
from ..fleet.store import count, note, sha
from . import gateway

DAY = 86400
REQUIRED = ("scope", "instrument", "hil", "gateway", "serial-test", "opc-test")


def window(s, asset, proofs, end=None):
    end = int(time.time()) if end is None else end
    active = {}
    for row in proofs:
        if row["status"] == "Accepted" and row["reviewed"] <= end:
            active.setdefault(row["kind"], row)
    missing = [k for k in REQUIRED if k not in active]
    if missing:
        return dict(ready=False, missing=missing, days=0, complete=0)
    started = max(active[k]["reviewed"] for k in REQUIRED)
    days = min(90, (end - started) // DAY)
    # Use full elapsed days anchored to the last prerequisite approval.
    finish = started + ((end - started) // DAY) * DAY
    start = finish - days * DAY
    covered = [0.0] * days
    cad = s.asset(asset).get("expected_seconds")
    if not cad:
        raise ValueError("Register the acquisition cadence")
    cursor = start
    for r in s.sql(
        "SELECT t,point,source,uid FROM samples WHERE asset=? AND t>? AND t<=? ORDER BY t",
        (asset, start, finish),
    ):
        x = json.loads(r["point"])
        t = r["t"]
        if (
            not r["source"].startswith("edge:")
            or not r["uid"]
            or x["flags"]
            or x["seconds"] > cad
        ):
            continue
        left = max(cursor, t - x["seconds"])
        while left < t:
            day = int((left - start) // DAY)
            until = min(t, start + (day + 1) * DAY)
            covered[day] += until - left
            left = until
        cursor = t
    complete = sum(v >= DAY * 0.99 for v in covered)
    return dict(
        start=start,
        end=finish,
        missing=[],
        days=days,
        complete=complete,
        ready=complete == 90,
        daily_pct=[round(100 * v / DAY, 4) for v in covered],
        prerequisites={k: active[k]["digest"] for k in REQUIRED},
    )


def reconcile(s, asset, p, actor, exclude=None):
    from .ledger import records, value

    rows = records(s, asset)
    claim = next(
        (
            r
            for r in rows
            if r["kind"] == "savings"
            and r["id"] == count(p["claim"])
            and r["status"] == "Accepted"
        ),
        None,
    )
    baseline = next(
        (r for r in rows if r["kind"] == "baseline" and r["status"] == "Accepted"), None
    )
    if not claim or not baseline:
        raise ValueError("Need approved baseline and savings comparison")
    if actor in (claim["author"], claim["reviewer"]):
        raise PermissionError("Use a separate meter assessor")
    if any(
        r["id"] != exclude
        and r["kind"] == "meter"
        and r["status"] != "Rejected"
        and r["body"]["meter"]["claim"] == claim["id"]
        for r in rows
    ):
        raise ValueError("Duplicate reconciliation")
    c = claim["body"]["comparison"]
    current = value(s, asset, c, claim["id"])
    c = dict(c)
    c.setdefault("band_ids", current["band_ids"])
    if current != c:
        raise ValueError("Claim changed")
    # Independently aggregated reference readings for the same matched duty bands.
    sheet = p["sheet"]
    if (
        sheet["start"] != c["start"]
        or sheet["end"] != c["end"]
        or sheet["intervention"] != c["intervention"]
        or sheet["asset"] != asset
    ):
        raise ValueError("Reference period or asset differs")
    if number(sheet["tariff"]) != c["tariff"] or number(sheet["cost"]) != c["cost"]:
        raise ValueError("Tariff or cost differs")
    bands = sheet["bands"]
    if (
        not isinstance(bands, list)
        or len(bands) != c["bands"]
        or sorted(note(r["id"]) for r in bands) != c["band_ids"]
    ):
        raise ValueError("Check matched meter bands")
    expected = sum(
        number(r["before_kwh"])
        * number(r["after_m3"], 0.001)
        / number(r["before_m3"], 0.001)
        for r in bands
    )
    observed = sum(number(r["after_kwh"]) for r in bands)
    bound = number(sheet["uncertainty_kwh"], 1e-6)
    deviation = abs(expected - c["expected_kwh"]) + abs(observed - c["observed_kwh"])
    if deviation > bound:
        raise ValueError("Outside supplied uncertainty")
    net = (expected - observed) * c["tariff"] - c["cost"]
    return dict(
        claim=claim["id"],
        claim_digest=claim["digest"],
        baseline_digest=baseline["digest"],
        meter=note(sheet["serial"]),
        reference_sha256=sha(sheet),
        excluded=[claim["author"], claim["reviewer"]],
        deviation_kwh=deviation,
        net_inr=round(net, 2),
        lower_inr=round(net - bound * c["tariff"], 2),
    )


async def soak(cfg, path, n):
    if not 3 <= count(n) <= 10000:
        raise ValueError("Use 3 to 10000 samples")
    gateway.mapping(cfg)
    interval = number(cfg["seconds"], 1, 86400)
    start = time.monotonic()
    delays = []
    previous = None
    for i in range(n):
        goal = start + i * interval
        await asyncio.sleep(max(0, goal - time.monotonic()))
        snapshot = await gateway.sample(cfg)
        # Reject repeated/stalled server clocks, even when a different tag updates.
        stamps = {k: v["t"] for k, v in snapshot.items()}
        if previous and any(t <= previous[k] for k, t in stamps.items()):
            raise ValueError("OPC UA source timestamp stalled")
        item = gateway.queue(cfg, snapshot, path)
        if not item["added"]:
            raise ValueError("Duplicate queued sample")
        delays.append(time.monotonic() - goal)
        previous = stamps
    return dict(
        device=cfg["device"],
        configuration=sha(cfg),
        samples=n,
        last=item["t"],
        mean_s=mean(delays),
        worst_s=max(delays),
        late=sum(v > interval for v in delays),
    )


def estimate(peers, age):
    """Pooled log-duration reference. Flag expired estimates instead of implying exact failure."""
    if len(peers) < 3:
        raise ValueError("Need three complete peer histories")
    center = math.exp(mean(math.log(number(t, 0.00001)) for t in peers))
    return dict(
        remaining_min=max(0, center - number(age)), beyond_reference=age >= center
    )


def duration_band(durations):
    """Reuse original 3/9/3 split. Calibrate maximum residual per machine."""
    train = [v for k, v in durations.items() if k.endswith("_1")]
    center = estimate(train, 0)["remaining_min"]

    def errors(end):
        for age in range(5, end):
            yield abs(max(age, center) - end)

    cal = sorted(max(errors(t)) for k, t in durations.items() if k[-1] in "234")
    held = {k: v for k, v in durations.items() if k.endswith("_5")}
    if (len(train), len(cal), len(held)) != (3, 9, 3):
        raise ValueError("Unexpected split")
    radius = cal[math.ceil(0.9 * (len(cal) + 1)) - 1]

    def width(age):
        remaining = max(0, center - age)
        return remaining + radius - max(0, remaining - radius)

    return dict(
        training_center_min=center,
        radius_min=radius,
        target=0.9,
        calibration=len(cal),
        test=len(held),
        covered=sum(max(errors(end)) <= radius for end in held.values()),
        mean_width_h=round(
            mean(mean(width(a) for a in range(5, end)) for end in held.values()) / 60, 4
        ),
        point_mae_h=round(mean(mean(errors(end)) for end in held.values()) / 60, 4),
        warning="Same previously examined holdout. Wide intervals with zero lower bounds. No field guarantee.",
    )


def benchmark():
    from ..bearings import SHA256
    from ..data import ROOT

    data = json.loads((ROOT / "reports/bearings.json").read_text())
    if data["archive_sha256"] != SHA256:
        raise ValueError("Unexpected source")
    durations = {r["bearing"]: r["snapshots"] - 1 for r in data["folds"]}
    rows = []
    for key, stop in durations.items():
        peers = [v for k, v in durations.items() if k != key]
        center = estimate(peers, 0)["remaining_min"]
        errors = [abs(max(age, center) - stop) for age in range(5, stop)]
        rows.append(
            dict(
                asset=key,
                mae_min=round(mean(errors), 3),
                past_reference=sum(i >= center for i in range(5, stop)),
            )
        )
    return dict(
        source=data["source"],
        archive=SHA256,
        forest_mae_min=data["asset_mean_mae_minutes"],
        pooled_mae_min=round(mean(r["mae_min"] for r in rows), 2),
        folds=rows,
        interval=duration_band(durations),
        scope="Exploratory leave-one-bearing-out comparison on 15 histories, minute five to last record. Age-only baseline selected after comparing alternatives on these data. Deployed predictions unchanged.",
    )
