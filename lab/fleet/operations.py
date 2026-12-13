"""Production, reliability and advisory scheduling. No outbound commands or purchases."""

import json
import math
import time
from collections import defaultdict

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp

from ..line import oee
from .analysis import number
from .store import code, dump

DEFAULT = [15] * 6 + [50] * 2 + [100] * 10 + [65] * 4 + [25] * 2


def register(s, p):
    site, line = code(p["site"]), code(p["line"])
    t = p["end"]
    planned = number(p["planned_min"], 1, 1440)
    if type(t) is not int or t <= 0 or t > time.time() + 5:
        raise ValueError("Use an observed shift end time")
    start = t - planned * 60
    if not any(
        a["site"] == site and a["line"] == line
        for a in (json.loads(r[0]) for r in s.sql("SELECT meta FROM assets"))
    ):
        raise ValueError("Use a registered site and production line")
    if s.one(
        "SELECT 1 FROM shifts WHERE site=? AND line=? AND end>? AND start<?",
        (site, line, start, t),
        False,
    ):
        raise ValueError("Production windows overlap")
    args = [p[k] for k in ("run_min", "ideal_hourly", "output", "accepted")]
    result = oee(planned, *args)
    s.sql(
        "INSERT INTO shifts VALUES(?,?,?,?,?)",
        (site, line, start, t, dump(dict(**p, **result))),
    )
    return result


def calendar(s, site):
    row = s.one("SELECT value FROM config WHERE name=?", ("demand:" + site,), False)
    return json.loads(row["value"]) if row else None


def profile(s, p):
    site = code(p["site"])
    demand = p["hourly"]
    if (
        not isinstance(demand, list)
        or len(demand) != 24
        or any(type(x) is not int or x < -1 or x > 100 for x in demand)
    ):
        raise ValueError(
            "Use 24 UTC hourly demand percentages with -1 for unavailable windows"
        )
    s.sql("INSERT OR REPLACE INTO config VALUES(?,?)", ("demand:" + site, dump(demand)))
    return demand


def quality(jobs):
    # Inspectors provide an outcome for the alert, not for the current repair attempt.
    labels = [
        bool(j.get("fault_confirmed") or j.get("confirmed"))
        for j in jobs
        if j["source"] not in ("watchdog", "evidence")
        and ("confirmed" in j or j.get("fault_confirmed"))
    ]
    v = dict(reviewed=len(labels), recent=None, prior=None, review=False)
    if len(labels) >= 20:
        v.update(recent=sum(labels[:20]) / 20)
    if len(labels) >= 40:
        prior = sum(labels[20:40]) / 20
        v.update(prior=prior, review=prior - v["recent"] >= 0.15 - 1e-9)
    return v


def procure(assets, jobs, inventory, now):
    # Count open claims separately. The risk contribution ignores units with an open job.
    byid = {a["id"]: a for a in assets}
    tentative = defaultdict(int)
    busy = set()
    extra = defaultdict(float)
    for j in jobs:
        if j["source"] in ("watchdog", "evidence") or j["status"] in (
            "Closed",
            "Dismissed",
        ):
            continue
        busy.add(j["asset"])
        if j["status"] == "Review" and j.get("confirmed", True):
            tentative[byid[j["asset"]]["site"], j["part"]] += 1
    stock = {(p["site"], p["sku"]): p for p in inventory}
    for a in assets:
        risk = a["risk"]["720"]
        if a["id"] in busy or not a["condition"]["causes"] or a["stale"] or not risk:
            continue
        key = (a["site"], a["condition"]["causes"][0]["part"])
        if key in stock and key[1] != "SENSOR":
            # Constant-hazard screening proxy, assuming continuous duty for the lead time.
            extra[key] += 1 - (1 - risk) ** (stock[key]["lead"] / 30)
    rows = []
    for key, p in stock.items():
        if key[1] == "INSPECTION":
            continue
        potential = tentative[key] + extra[key]
        forecast = (
            p["waiting"] + max(p["forecast"], math.ceil(potential)) + p["reserve"]
        )
        qty = max(0, forecast - p["qty"])
        rows.append(
            dict(
                **p,
                review_units=tentative[key],
                risk_units=round(extra[key], 3),
                suggested=qty,
                earliest_arrival=now + 86400 * p["lead"],
                shortage=p["waiting"] > p["qty"],
            )
        )
    return sorted(
        rows, key=lambda x: (-x["shortage"], -x["suggested"], x["site"], x["sku"])
    )


def overview(s, site=""):
    data = s.fleet()
    assets = [a for a in data["assets"] if not site or a["site"] == site]
    keys = {a["id"] for a in assets}
    jobs = [j for j in data["jobs"] if j["asset"] in keys]
    inventory = [p for p in data["inventory"] if not site or p["site"] == site]
    now = int(time.time())
    shifts = [
        json.loads(r[0])
        for r in s.sql(
            "SELECT body FROM shifts WHERE (site=? OR ?='') AND end>? ORDER BY end DESC LIMIT 60",
            (site, site, now - 30 * 86400),
        )
    ]
    return dict(
        synthetic=s.demo,
        t=now,
        site=site,
        shifts=shifts,
        precision=quality(jobs),
        spares=procure(assets, jobs, inventory, now),
        calendar=calendar(s, site) if site else None,
        sites=sorted({a["site"] for a in assets}),
    )


def schedule(s, p):
    """Binary scheduling with a single crew, part stock and overlapping interval constraints."""
    site, tech = code(p["site"]), code(p["tech"])
    demand = calendar(s, site)
    if demand is None:
        raise ValueError("Set this site's hourly production profile before scheduling")
    if not s.demo and not s.one(
        "SELECT 1 FROM users WHERE name=? AND role IN ('technician','engineer','admin')",
        (tech,),
        False,
    ):
        raise ValueError("Select an enrolled technician")
    data = s.fleet()
    assets = {a["id"]: a for a in data["assets"] if a["site"] == site}
    parts = {p["sku"]: p["qty"] for p in data["inventory"] if p["site"] == site}
    start = (int(time.time()) // 3600 + 1) * 3600
    candidates = []
    busy = [j for j in data["jobs"] if j["status"] == "Scheduled"]
    jobs = [
        j
        for j in data["jobs"]
        if j["asset"] in assets
        and j["status"] == "Review"
        and j["source"] != "watchdog"
        and j.get("confirmed", True)
    ]
    jobs.sort(
        key=lambda j: (
            -assets[j["asset"]].get("criticality", 1),
            j["state"] != "Urgent",
            j["created"],
        )
    )
    constraints = defaultdict(list)
    limits = {}
    for j in jobs[:24]:
        a = assets[j["asset"]]
        duration = math.ceil(max(0.25, a.get("outage_h", 1)))
        weight = (
            a.get("criticality", 1)
            * (3 if j["state"] == "Urgent" else 1)
            * (1 + (a["risk"]["720"] or 0))
        )
        part = None if j["source"] == "evidence" else j["part"]
        if duration > 48 or (part and not parts.get(part)):
            continue
        for offset in range(49 - duration):
            t = start + offset * 3600
            hours = range(t, t + duration * 3600, 3600)
            if any(
                (b["tech"] == tech or b["asset"] == j["asset"])
                and b["scheduled"] < t + duration * 3600
                and b["end"] > t
                for b in busy
            ):
                continue
            levels = [demand[(h // 3600) % 24] for h in hours]
            if min(levels) < 0:
                continue
            loss = sum(levels) / 100 * a.get("downtime_inr_h", 0)
            # Minimize production disruption and delay, penalizing deferral by urgency.
            score = sum(levels) / 100 + weight * offset / 24 - 100 * weight
            for key in [("job", j["id"]), *[("hour", h) for h in hours]]:
                constraints[key].append(len(candidates))
                limits[key] = 1
            if part:
                constraints["stock", part].append(len(candidates))
                limits["stock", part] = parts[part]
            candidates.append(
                dict(
                    job=j["id"],
                    asset=j["asset"],
                    start=t,
                    end=t + duration * 3600,
                    tech=tech,
                    cost=round(loss, 2) if "downtime_inr_h" in a else None,
                    confirmed=j.get("confirmed", False),
                    needs_part=bool(part),
                    score=score,
                )
            )
    selected = []
    if candidates:
        m = np.zeros((len(constraints), len(candidates)))
        for i, idx in enumerate(constraints.values()):
            m[i, idx] = 1
        result = milp(
            [c["score"] for c in candidates],
            integrality=np.ones(len(candidates)),
            bounds=Bounds(0, 1),
            constraints=LinearConstraint(m, 0, list(limits.values())),
            options={"time_limit": 4},
        )
        if not result.success:
            raise ValueError("No verified scheduling solution within time budget")
        selected = sorted(
            [c for c, k in zip(candidates, result.x) if k > 0.5],
            key=lambda c: c["start"],
        )
    placed = {x["job"] for x in selected}
    return dict(
        assignments=selected,
        deferred=[j["id"] for j in jobs if j["id"] not in placed],
        start=start,
    )


def accept(s, p, actor):
    match = next(
        (
            v
            for v in schedule(s, p)["assignments"]
            if v["job"] == p["job"]
            and v["start"] == p["start"]
            and v["asset"] == p["asset"]
        ),
        None,
    )
    if not match or not match["confirmed"]:
        raise ValueError("Recheck the inspection, inventory and current proposal")
    return s.transition(match["asset"], match, actor, "approve")


def handle(s, op, p, actor):
    if op == "operations":
        return overview(s, p.get("site", ""))
    if op == "production":
        return register(s, p)
    if op == "demand":
        return profile(s, p)
    if op == "allocation":
        return schedule(s, p)
    if op == "book":
        return accept(s, p, actor)
    if op == "report":
        from .report import document

        return {"html": document(s, p.get("site", ""))}
    raise ValueError("Unknown planning operation")
