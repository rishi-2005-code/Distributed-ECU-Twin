"""Site-scoped console. Reports and operational evidence follow independent paths."""

import json
import time
from collections import Counter

from ..fleet.store import code, count, dump, note, sha
from ..pilot.ledger import records
from ..pilot.ledger import review as readiness
from . import flag, report, review, whole

SCHEMA = (
    review.SCHEMA
    + """
CREATE TABLE IF NOT EXISTS studies(id INTEGER PRIMARY KEY, asset TEXT, t INTEGER, author TEXT, reference TEXT, digest TEXT UNIQUE, result TEXT);
CREATE TABLE IF NOT EXISTS terms(id INTEGER PRIMARY KEY, plan TEXT, expires INTEGER, seats INTEGER, reference TEXT, author TEXT);
"""
)
TEMPLATES = {
    "Wastewater": ["Lift pump", "Standby pump", "Aeration blower"],
    "Cement": ["Kiln drive", "Mill fan", "Conveyor"],
    "Textile": ["Spindle motor", "Loom drive", "Exhaust fan"],
    "Steel": ["Rolling drive", "Cooling pump", "Fume fan"],
    "Oil and gas": ["Transfer pump", "Compressor", "Cooling fan"],
    "Manufacturing": ["Conveyor", "Compressor", "Spindle motor"],
}


def terms(s):
    record = s.one(
        "SELECT id,plan,seats,expires FROM terms ORDER BY id DESC LIMIT 1",
        required=False,
    )
    n = s.one("SELECT COUNT(*) AS n FROM assets")["n"]
    if record:
        record.update(
            active=record["expires"] > time.time() and record["plan"] != "Cancelled",
            registered=n,
        )
    return record


def provision(s, p):
    template = p["template"]
    if template not in TEMPLATES:
        raise ValueError("Unknown industry")
    site = code(p["site"])
    prefix = code(p["prefix"])
    assets = [
        dict(
            id=code(f"{prefix}-{i:03}"),
            name=name,
            site=site,
            line=code(p["line"]),
            family=name.lower().replace(" ", "-"),
            kind="pump" if "pump" in name else "motor",
        )
        for i, name in enumerate(TEMPLATES[template], 1)
    ]
    collisions = [
        a["id"]
        for a in assets
        if s.one("SELECT id FROM assets WHERE id=?", (a["id"],), False)
    ]
    if collisions:
        raise ValueError("Prefix in use")
    if flag(p["commit"]):
        contract = terms(s)
        if contract and (
            not contract["active"]
            or contract["registered"] + len(assets) > contract["seats"]
        ):
            raise ValueError(
                "Review subscription and asset allowance before bulk onboarding"
            )
        for a in assets:
            s.register(a)
    return assets


def warranty(s, p):
    k = s.asset(p["asset"])["id"]
    job = s.job(k, count(p["job"]))
    docs = [r for r in records(s, k) if r["kind"] == "warranty"]
    if (
        not docs
        or docs[0]["status"] != "Accepted"
        or job["status"] != "Closed"
        or not job.get("fault_confirmed")
    ):
        raise ValueError("Need current reviewed warranty and a closed confirmed repair")
    ticket = dict(
        asset=k,
        order=job["id"],
        cause=job["cause"],
        evidence=docs[0]["digest"],
        expires=docs[0]["expires"],
        opened=job["created"],
        completed=job["completed"],
        status="Draft for manual review of terms and eligibility",
    )
    return dict(ticket=ticket, digest=sha(ticket))


def dossier(s, k):
    if not k:
        return None
    snapshot = readiness(s, k)
    checks = {
        name: dict(Counter(r["status"] for r in rows))
        for name, rows in snapshot["checks"].items()
    }
    # Exclude actor names, notes, asset identifiers, site names and raw readings.
    return dict(
        product=snapshot["product"],
        source="Demo" if s.demo else "Single asset, site database",
        as_of=snapshot["as_of"],
        checks=checks,
        audit_head=s.audit()["head"],
        reviewed_comparisons=snapshot["billing"]["comparisons"],
        scope="Inventory only. No investment assurance, site acceptance or certification.",
    )


def handle(s, op, p, actor):
    k = p.get("asset")
    if op == "engineering":
        latest = None
        if k:
            s.asset(k)
            latest = s.one(
                "SELECT id,t,reference,result FROM studies WHERE asset=? ORDER BY id DESC LIMIT 1",
                (k,),
                False,
            )
            if latest:
                latest["result"] = json.loads(latest["result"])
        return dict(
            examples=report.demo_reports() if s.demo else [],
            benchmark=report.benchmarks(),
            dossier=dossier(s, k),
            review=review.queue(s),
            templates=TEMPLATES,
            terms=terms(s),
            latest=latest,
        )
    if s.demo:
        raise PermissionError("Site workflow requires a separate site database")
    if op == "onboard":
        return provision(s, p)
    if op == "agreement":
        plan = p["plan"]
        if plan not in ("Pilot", "Annual", "Cancelled"):
            raise ValueError("Unknown plan")
        expiry = whole(p["expires"], 0, 253402300799)
        if plan != "Cancelled" and expiry <= time.time():
            raise ValueError("Supply a future expiry")
        s.sql(
            "INSERT INTO terms(plan,expires,seats,reference,author) VALUES(?,?,?,?,?)",
            (plan, expiry, whole(p["assets"], 1, 10**6), note(p["reference"]), actor),
        )
        return terms(s)
    if op == "claim":
        return warranty(s, p)
    if op == "attach_study":
        s.asset(k)
        if p["input"]["origin"] != "import":
            raise ValueError("Site uploads require imported data")
        data = report.analyze(p["input"])
        row = s.sql(
            "INSERT INTO studies(asset,t,author,reference,digest,result) VALUES(?,?,?,?,?,?)",
            (
                k,
                int(time.time()),
                actor,
                note(p["reference"]),
                data["digest"],
                dump(data),
            ),
        )
        return dict(id=row.lastrowid, digest=data["digest"])
    return review.handle(s, op, p, actor)
