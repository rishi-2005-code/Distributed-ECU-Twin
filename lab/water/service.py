"""Use existing transaction, role and audit boundaries for the pump desk."""

import json

from ..data import ROOT
from ..pilot import field, ledger
from . import access, planner, twin, witness

SCHEMA = access.SCHEMA + witness.SCHEMA
READ = {"water", "water_plan", "review_status"}
OPS = READ | {
    "book_plan",
    "enroll_evaluator",
    "review_packet",
    "accept_opinion",
    "device_policy",
    "quarantine",
    "clear_device",
    "oem_grant",
    "oem_revoke",
}


def latest(s, k):
    row = s.one(
        """SELECT id,reference,t,result FROM studies
                 WHERE asset=? AND json_type(result,'$.pump_twin')='object'
                 ORDER BY id DESC LIMIT 1""",
        (k,),
        False,
    )
    if row:
        row["result"] = json.loads(row["result"])["pump_twin"]
    return row


def handle(s, op, p, actor):
    if op == "water":
        k = p.get("asset")
        if k:
            s.asset(k)
        run = None
        bench = None
        evaluator = None
        if not s.demo and k:
            records = ledger.records(s, k)
            run = field.window(s, k, records)
            bench = next(
                (
                    dict(status=r["status"], raw=r["digest"])
                    for r in records
                    if r["kind"] == "pump-bench"
                ),
                None,
            )
            evaluator = s.one(
                "SELECT organisation FROM evaluators WHERE asset=?", (k,), False
            )
            if evaluator:
                try:
                    evaluator["receipt"] = witness.handle(s, "review_status", p)
                except (ValueError, PermissionError):
                    evaluator["receipt"] = None
        return dict(
            measured=json.loads((ROOT / "reports/pump-cycles.json").read_text())[
                "overall"
            ]
            if s.demo
            else None,
            exercises=twin.library() if s.demo else [],
            plan=planner.example() if s.demo else None,
            latest=latest(s, k) if k else None,
            devices=access.devices(s),
            trial=run,
            bench=bench,
            evaluator=evaluator,
            clients=s.many(
                "SELECT client,site,expires,revoked FROM partners ORDER BY client"
            ),
        )
    if op == "water_plan":
        return planner.solve(s, p["request"])
    if op == "book_plan":
        return planner.book(s, p, actor)
    if op == "oem_grant":
        return access.grant(s, p)
    if op == "oem_revoke":
        return access.revoke(s, p)
    if op in ("device_policy", "quarantine", "clear_device"):
        return access.manage(s, op, p, actor)
    return witness.handle(s, op, p)
