"""Optimize assignments at approved shutdown starts. Only a reviewed proposal can book."""

import time
from collections import defaultdict

import numpy as np
from scipy.optimize import Bounds, LinearConstraint, milp
from scipy.sparse import coo_matrix

from ..fleet.store import code, sha
from ..works import items, number, whole


def solve(s, request):
    site = code(request["site"])
    budget = number(request["budget_inr"])
    shifts = []
    now = int(time.time())
    for w in items(request["shifts"], 1, 24):
        start = whole(w["start"], now + 1, now + 366 * 86400)
        end = whole(w["end"], start + 1, start + 86400)
        if shifts and start < shifts[-1]["end"]:
            raise ValueError("Sort distinct service windows")
        people = {}
        for row in items(w["crew"], 1, 12):
            tech = code(row["tech"])
            if tech in people:
                raise ValueError("Duplicate crew member")
            if not s.demo:
                s.one(
                    "SELECT name FROM users WHERE name=? AND role IN ('admin','engineer','technician')",
                    (tech,),
                )
            people[tech] = set(map(code, items(row["families"], 1, 20)))
        shifts.append(
            dict(
                start=start, end=end, crew=people, capacity=whole(w["capacity"], 1, 12)
            )
        )
    jobs = s.jobs()
    scheduled = [j for j in jobs if j["status"] == "Scheduled"]
    pending = [
        j
        for j in jobs
        if j["status"] == "Review"
        and j.get("source") != "watchdog"
        and s.asset(j["asset"])["site"] == site
    ]
    if len(pending) > 100:
        raise ValueError("Review large backlogs separately")
    stock = s.many("SELECT * FROM parts WHERE site=? ORDER BY sku", (site,))
    available = {r["sku"]: max(0, r["qty"] - r["reserve"]) for r in stock}
    proposals = []
    rows = defaultdict(dict)
    limits = {}

    def bound(key, limit, weight=1):
        limits[key] = limit
        rows[key][len(proposals)] = weight

    reasons = {}
    for job in pending:
        key = job["asset"]
        a = s.asset(key)
        jid = job["id"]
        reasons[jid] = "Inspection required"
        if not job.get("confirmed"):
            continue
        if not all(k in a for k in ("outage_h", "repair_inr", "criticality")):
            reasons[jid] = "Missing duration, priority or cost"
            continue
        cost = a["repair_inr"]
        part = job["part"] if job["source"] != "evidence" else None
        if cost > budget:
            reasons[jid] = "Over budget"
            continue
        if part and not available.get(part, 0):
            reasons[jid] = "Insufficient free stock"
            continue
        reasons[jid] = "No eligible crew or downtime"
        duration = int(3600 * max(0.25, a["outage_h"]))
        for i, w in enumerate(shifts):
            start = w["start"]
            if start + duration > w["end"]:
                continue
            busy = [
                j for j in scheduled if j["scheduled"] < w["end"] and j["end"] > start
            ]
            local = [
                s.asset(j["asset"]) for j in busy if s.asset(j["asset"])["site"] == site
            ]
            free = w["capacity"] - len(local)
            if free < 1 or any(b["line"] == a["line"] for b in local):
                continue
            for tech, skills in sorted(w["crew"].items()):
                if a["family"] not in skills or any(j["tech"] == tech for j in busy):
                    continue
                bound(("crew", i, tech), 1)
                bound(("line", i, a["line"]), 1)
                bound(("shift", i), free)
                bound(("job", jid), 1)
                bound(("budget", site), budget, cost)
                if part:
                    bound(("part", part), available[part])
                proposals.append(
                    dict(
                        job=jid,
                        asset=key,
                        tech=tech,
                        start=start,
                        end=start + duration,
                        part=part,
                        cost_inr=cost,
                        priority=a["criticality"],
                        slot=i,
                    )
                )
                reasons[jid] = "Competing stock, budget or crew"
    chosen = []
    if proposals:
        data = [
            (i, j, v) for i, row in enumerate(rows.values()) for j, v in row.items()
        ]
        r, c, v = zip(*data)
        m = coo_matrix((v, (r, c)), shape=(len(rows), len(proposals))).tocsc()
        score = [
            -100000 * j["priority"] ** 2
            + (j["slot"] + 1) * j["priority"]
            + j["cost_inr"] / max(budget, 1)
            for j in proposals
        ]
        result = milp(
            score,
            integrality=np.ones(len(score)),
            bounds=Bounds(0, 1),
            constraints=LinearConstraint(m, 0, list(limits.values())),
            options={"time_limit": 3, "mip_rel_gap": 0},
        )
        if not result.success:
            raise ValueError("No proven optimum in time limit. Reduce scope.")
        chosen = [j for j, take in zip(proposals, result.x) if take > 0.5]
        for j in chosen:
            reasons.pop(j["job"])
    out = dict(
        assignments=chosen,
        unassigned=[dict(job=k, reason=v) for k, v in reasons.items()],
        spend_inr=sum(j["cost_inr"] for j in chosen),
    )
    return dict(**out, digest=sha([request, out, pending, scheduled, stock]))


def book(s, p, actor):
    result = solve(s, p["request"])
    if p["digest"] != result["digest"] or not result["assignments"]:
        raise ValueError("Empty or changed plan. Recompute first.")
    for j in result["assignments"]:
        job = s.transition(
            j["asset"],
            dict(job=j["job"], tech=j["tech"], start=j["start"]),
            actor,
            "approve",
        )
        if job["status"] != "Scheduled" or job["scheduled"] != j["start"]:
            raise ValueError("Reservation conflict")
    return result


def example():
    from ..fleet.store import Store

    s = Store(demo=True)
    try:
        with s.db:
            for i in range(4):
                k = f"P-0{i + 1}"
                s.register(
                    dict(
                        id=k,
                        name=k,
                        family="pump",
                        site="Training",
                        line=f"Line-{i // 2}",
                        criticality=5 - i,
                        outage_h=1,
                        repair_inr=1800 + i * 250,
                    )
                )
                s.open_job(
                    k,
                    dict(
                        source="manual",
                        part="SEAL",
                        history=[],
                        confirmed=i != 3,
                        cause="Review",
                    ),
                )
            s.sql("INSERT INTO parts VALUES('Training','SEAL',3,7,1)")
        t = (int(time.time()) // 86400 + 1) * 86400 + 7200
        return solve(
            s,
            dict(
                site="Training",
                budget_inr=5000,
                shifts=[
                    dict(
                        start=x,
                        end=x + 7200,
                        capacity=1,
                        crew=[dict(tech="Crew-A", families=["pump"])],
                    )
                    for x in (t, t + 86400)
                ],
            ),
        )
    finally:
        s.db.close()
