"""Local pilot evidence, independent review, operating KPIs and comparison ledger."""

import json
import re
import time

from ..data import ROOT
from ..fleet.analysis import number
from ..fleet.services import pilot
from ..fleet.store import code, count, dump, note, sha
from . import field
from .condition import diagnose, profile, transfer, twin, waste

SCHEMA = """
CREATE TABLE IF NOT EXISTS proofs(
 id INTEGER PRIMARY KEY, asset TEXT NOT NULL, kind TEXT NOT NULL, submitted INTEGER NOT NULL,
 author TEXT NOT NULL, body TEXT NOT NULL, digest TEXT UNIQUE NOT NULL, expires INTEGER,
 status TEXT NOT NULL, reviewer TEXT, decision TEXT, reviewed INTEGER);
CREATE INDEX IF NOT EXISTS proofs_by_asset ON proofs(asset,kind,id);
CREATE TABLE IF NOT EXISTS plates(asset TEXT PRIMARY KEY, spec TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS remote_jobs(item INTEGER PRIMARY KEY, status TEXT, updated INTEGER, digest TEXT);
"""
TRACKS = {
    "Physical hardware": {
        "instrument": "Independent calibration",
        "hil": "Four-board serial replay",
        "endurance": "Timing and endurance",
        "environment": "Enclosure and EMC review",
        "serial-test": "Timed serial firmware regression",
    },
    "Commercial": {
        "scope": "Customer acceptance plan",
        "baseline": "Meter and tariff approval",
        "savings": "Reviewed savings comparison",
        "signoff": "Customer acceptance",
        "meter": "Independent meter reconciliation",
    },
    "Deployment": {
        "gateway": "Read-only gateway test",
        "rollback": "Recovery and rollback drill",
        "security": "Access and network review",
        "offline": "30-day offline replay",
        "erp": "External work order receipt",
        "pilot": "90-day operating record",
        "opc-test": "OPC UA acquisition run",
    },
}
OTHER = {
    "component",
    "warranty",
    "maintenance",
    "calibration",
    "release",
    "diagram",
    "calibration-rul",
    "pump-bench",
}
KINDS = set().union(*TRACKS.values(), OTHER)


def value(s, key, p, exclude=None):
    """Match pre/post throughput within speed, load and head bands. Include losses."""
    split = p["intervention"]
    days = count(p["days"])
    if type(split) is not int or not 1 <= days <= 90:
        raise ValueError("Use a timestamp and 1–90 complete days")
    span = days * 86400
    start, end = split - span, split + span
    if start < 0 or end > int(time.time()):
        raise ValueError("Complete both periods first")
    for row in s.many(
        "SELECT id,body FROM proofs WHERE kind='savings' AND asset=? AND status!='Rejected'",
        (key,),
    ):
        old = json.loads(row["body"])["comparison"]
        if row["id"] != exclude and start < old["end"] and end > old["start"]:
            raise ValueError("Overlapping claims would count the same intervals twice")
    tariff = number(p["tariff"], 0.001, 100000)
    cost = number(p["cost"])
    before, after = {}, {}
    for row in s.sql(
        "SELECT t,point,result FROM samples WHERE asset=? AND t>? AND t<=? ORDER BY t",
        (key, start, end),
    ):
        x = json.loads(row["point"])
        cut = start if row["t"] <= split else split
        if (
            x["flags"]
            or row["t"] - x["seconds"] < cut
            or x["rpm"] < 1
            or not x.get("flow_m3h")
            or x.get("load_pct") is None
            or x.get("head_m") is None
        ):
            continue
        band = json.loads(row["result"])["mode"]
        totals = (before if cut == start else after).setdefault(band, [0.0, 0.0, 0.0])
        h = x["seconds"] / 3600
        totals[0] += x["kw"] * h
        totals[1] += x["flow_m3h"] * h
        totals[2] += x["seconds"]
    match = sorted(before.keys() & after.keys())
    pre = sum(before[b][2] for b in match)
    post = sum(after[b][2] for b in match)
    if min(pre, post) < span * 0.8:
        raise ValueError("Under 80% matched running time in one or both windows")
    expected = sum(before[b][0] / before[b][1] * after[b][1] for b in match)
    observed = sum(after[b][0] for b in match)
    delta = expected - observed
    return dict(
        start=start,
        end=end,
        days=days,
        intervention=split,
        tariff=tariff,
        cost=cost,
        bands=len(match),
        band_ids=match,
        coverage=round(min(pre, post) / span, 4),
        expected_kwh=round(expected, 4),
        observed_kwh=round(observed, 4),
        change_kwh=round(delta, 4),
        gross_inr=round(delta * tariff, 2),
        net_inr=round(delta * tariff - cost, 2),
        payback_months=round(cost / (delta * tariff) * days / 30, 2)
        if delta > 0
        else None,
    )


def submit(s, p, actor):
    if s.demo:
        raise PermissionError("Use a separate site database for evidence")
    k = code(p["asset"])
    s.asset(k)
    kind = code(p["kind"])
    now = int(time.time())
    if kind not in KINDS:
        raise ValueError("Unsupported evidence type")
    digest = p["sha256"]
    if not re.fullmatch("[0-9a-f]{64}", digest):
        raise ValueError("SHA-256 of the original evidence required")
    expires = p.get("expires")
    if expires is not None and (
        type(expires) is not int or not now < expires <= 253402300799
    ):
        raise ValueError("Use a future UTC expiry")
    if kind in ("calibration", "instrument", "warranty") and not expires:
        raise ValueError("Record an expiry date")
    body = dict(reference=note(p["reference"]), summary=note(p["summary"], 1000))
    if kind == "savings":
        body["comparison"] = value(s, k, p)
    if kind == "meter":
        import hashlib

        sheet = note(p["document"], 400000)
        if hashlib.sha256(p["document"].encode()).hexdigest() != digest:
            raise ValueError("Reference file digest differs")
        body["sheet"] = json.loads(sheet)
        body["meter"] = field.reconcile(
            s, k, dict(claim=p["claim"], sheet=body["sheet"]), actor
        )
    if kind == "pilot":
        run = field.window(s, k, records(s, k))
        if not run["ready"]:
            raise ValueError(
                "Require 90 complete days of accepted edge telemetry after qualification"
            )
        body["window"] = run
        if count(p["days"]) != 90:
            raise ValueError("Use the agreed 90 day window")
        body.update(
            days=90,
            missed=count(p["missed"]),
            downtime_min=number(p["downtime_min"], 0, 129600),
            end=run["end"],
        )
    if kind == "erp":
        order = s.one(
            "SELECT o.reference,r.status FROM outgoing o JOIN jobs j ON j.id=o.job JOIN remote_jobs r ON o.id=r.item WHERE o.id=? AND j.asset=?",
            (count(p["item"]), k),
        )
        body.update(order, item=p["item"])
    if kind == "offline":
        body["days"] = number(p["days"], 30, 3650)
    if kind in ("instrument", "hil", "serial-test", "opc-test", "pump-bench"):
        raise ValueError(
            "Import instrument and HIL evidence with the host qualification tool"
        )
    return insert(s, k, kind, actor, body, digest, expires)


def insert(s, k, kind, actor, body, digest, expires=None):
    if s.demo:
        raise PermissionError("Site evidence only")
    s.asset(k)
    cursor = s.sql(
        "INSERT INTO proofs(asset,kind,submitted,author,body,digest,expires,status) VALUES(?,?,?,?,?,?,?,'Pending')",
        (k, kind, int(time.time()), actor, dump(body), digest, expires),
    )
    s.log(
        actor,
        "proof-added",
        k,
        dict(
            id=cursor.lastrowid,
            kind=kind,
            sha256=digest,
            record=sha(s.one("SELECT * FROM proofs WHERE id=?", (cursor.lastrowid,))),
        ),
    )
    return dict(id=cursor.lastrowid, status="Pending")


def decide(s, p, actor):
    row = s.one(
        "SELECT * FROM proofs WHERE id=? AND status='Pending'", (count(p["id"]),)
    )
    if p.get("asset", row["asset"]) != row["asset"]:
        raise ValueError("Review asset mismatch")
    records(s, row["asset"])
    if row["author"] == actor or s.demo:
        raise PermissionError("Independent site review required")
    now = int(time.time())
    decision = p["decision"]
    if decision not in ("Accepted", "Rejected"):
        raise ValueError("Choose a review decision")
    if decision == "Accepted":
        if row["expires"] and row["expires"] <= now:
            raise ValueError("Expired evidence")
        if row["kind"] == "pilot":
            body = json.loads(row["body"])
            if (
                not body.get("window")
                or field.window(s, row["asset"], records(s, row["asset"]), body["end"])
                != body["window"]
            ):
                raise ValueError("Observation window changed")
        if row["kind"] == "meter":
            body = json.loads(row["body"])
            m = body["meter"]
            if actor in m["excluded"]:
                raise PermissionError(
                    "Review must be independent of the original claim"
                )
            if (
                field.reconcile(
                    s,
                    row["asset"],
                    dict(claim=m["claim"], sheet=body["sheet"]),
                    row["author"],
                    row["id"],
                )
                != m
            ):
                raise ValueError("Meter reconciliation changed")
        if row["kind"] == "savings":
            old = json.loads(row["body"])["comparison"]
            current = value(s, row["asset"], old, row["id"])
            if "band_ids" not in old:
                current.pop("band_ids")
            if old != current:
                raise ValueError("Comparison changed. Reject and resubmit")
    s.sql(
        "UPDATE proofs SET status=?,reviewer=?,decision=?,reviewed=? WHERE id=?",
        (decision, actor, note(p["comment"], 500), now, row["id"]),
    )
    s.log(
        actor,
        "proof-reviewed",
        row["asset"],
        dict(
            id=row["id"],
            record=sha(s.one("SELECT * FROM proofs WHERE id=?", (row["id"],))),
        ),
    )
    return dict(id=row["id"], status=decision)


def records(s, k):
    rows = s.many("SELECT * FROM proofs WHERE asset=? ORDER BY id DESC", (k,))
    seals = {}
    for log in s.sql(
        "SELECT detail FROM journal WHERE asset=? AND action IN ('proof-added','proof-reviewed') ORDER BY id",
        (k,),
    ):
        seal = json.loads(log["detail"])
        seals[seal["id"]] = seal["record"]
    if len(rows) != len(seals) or any(sha(r) != seals.get(r["id"]) for r in rows):
        raise ValueError("Evidence differs from the review journal")
    for r in rows:
        r["body"] = json.loads(r["body"])
        if r["expires"] and r["expires"] <= time.time() and r["status"] == "Accepted":
            r["status"] = "Expired"
    return rows


def review(s, k):
    a = s.summary(k, True)
    model = s.model(k, a["condition"].get("mode", ""))
    plate = s.one("SELECT spec FROM plates WHERE asset=?", (k,), False)
    spec = json.loads(plate["spec"]) if plate else None
    proofs = records(s, k)
    accepted = {}
    for r in proofs:
        if r["status"] == "Accepted":
            accepted.setdefault(r["kind"], r)
    checks = {
        name: [
            dict(
                kind=kind,
                label=label,
                status=next(
                    (r["status"] for r in proofs if r["kind"] == kind), "Missing"
                ),
            )
            for kind, label in parts.items()
        ]
        for name, parts in TRACKS.items()
    }
    claims = [
        r["body"]["comparison"]
        for r in proofs
        if r["kind"] == "savings" and r["status"] == "Accepted"
    ]
    report = accepted.get("pilot", {}).get("body", {})
    progress = field.window(s, k, proofs)
    if report and not report.get("window"):
        report = {}
        next(r for r in checks["Deployment"] if r["kind"] == "pilot")["status"] = (
            "Legacy summary"
        )
    metrics = pilot(
        s, dict(days=90, missed=report.get("missed")), end=report.get("end")
    )
    now = int(time.time())
    ready_window = report and now - report["end"] < 86400 * 30
    metrics["availability"] = (
        1 - report["downtime_min"] / 129600 if ready_window else None
    )
    if not ready_window:
        metrics["recall"] = None
    metrics["hit_rate"] = (
        metrics["confirmed"] / metrics["reviewed"] if metrics["reviewed"] else None
    )
    metrics.pop("model_study", None)
    if s.demo:
        metrics = {k: None for k in metrics}
    eligible = (
        bool(ready_window)
        and metrics["assets"] == metrics["assets_with_cadence"]
        and metrics["assets"] >= 5
    )
    decided = eligible and metrics["unreviewed"] == 0
    targets = []

    def check(label, value, limit, ok):
        targets.append(
            dict(
                label=label,
                value=value,
                goal=limit,
                status="Unavailable"
                if value is None
                else "Met"
                if ok(value)
                else "Below target",
            )
        )

    check(
        "Valid intervals",
        metrics["valid_coverage_pct"] if eligible else None,
        "≥99%",
        lambda x: x >= 99,
    )
    check(
        "Availability",
        metrics["availability"] if eligible else None,
        "≥99.5%",
        lambda x: x >= 0.995,
    )
    check(
        "Precision",
        metrics["hit_rate"] if decided else None,
        "≥90%",
        lambda x: x >= 0.9,
    )
    check("Recall", metrics["recall"] if decided else None, "≥90%", lambda x: x >= 0.9)
    check(
        "False alerts per asset-month",
        metrics["false_per_asset_month"] if decided else None,
        "≤0.5",
        lambda x: x <= 0.5,
    )
    net = round(sum(x["net_inr"] for x in claims), 2) if claims else None
    check("Net savings", net, "> ₹0", lambda x: x > 0)
    check(
        "Latest payback",
        claims[0]["payback_months"] if claims else None,
        "<18 months",
        lambda x: x < 18,
    )
    if report and not ready_window:
        next(r for r in checks["Deployment"] if r["kind"] == "pilot")["status"] = (
            "Expired"
        )
    return dict(
        targets=targets,
        observation=progress,
        examples=json.loads((ROOT / "reports/pilot-examples.json").read_text())
        if s.demo
        else None,
        orders=s.many(
            "SELECT o.id,o.provider,o.reference,r.status,r.updated FROM outgoing o JOIN jobs j ON j.id=o.job JOIN remote_jobs r ON o.id=r.item WHERE j.asset=? ORDER BY r.updated DESC LIMIT 20",
            (k,),
        ),
        product="NeuroTwin Industrial Intelligence",
        demo=s.demo,
        asset=k,
        name=a["name"],
        site=a["site"],
        as_of=now,
        checks=checks,
        records=proofs,
        passport=spec,
        twin=twin(spec, a["reading"]) if not a["stale"] else None,
        screening=diagnose(a, model),
        energy_flags=waste(a),
        metrics=metrics,
        billing=dict(
            reconciled=[
                dict(
                    id=r["id"],
                    net_inr=r["body"]["meter"]["net_inr"],
                    lower_inr=r["body"]["meter"]["lower_inr"],
                )
                for r in proofs
                if r["kind"] == "meter"
                and r["status"] == "Accepted"
                and any(
                    c["kind"] == "savings"
                    and c["status"] == "Accepted"
                    and c["id"] == r["body"]["meter"]["claim"]
                    for c in proofs
                )
            ],
            comparisons=len(claims),
            net_inr=net,
        ),
        latest=a["last"],
        history=[
            dict(t=r["t"], kw=r["x"]["kw"] if not r["x"]["flags"] else None)
            for r in a["observations"][-36:]
        ],
        scope="Evidence inventory per asset. Operating metrics cover this database. No certificate or permission to operate.",
    )


def handle(s, op, p, actor):
    if op == "industry":
        return review(s, p["asset"])
    if op == "proof":
        return submit(s, p, actor)
    if op == "judge":
        return decide(s, p, actor)
    if op == "transfer":
        return transfer(s, p["asset"], p["peer"], p["band"])
    if op == "comparison":
        return value(s, p["asset"], p)
    if op == "nameplate":
        a = s.asset(p["asset"])
        spec = profile(p)
        if a["serial"] not in ("Unknown", spec["serial"]):
            raise ValueError("Nameplate serial mismatch")
        if a["kind"] != "pump":
            raise ValueError("Use a pump asset")
        s.sql("INSERT INTO plates VALUES(?,?)", (a["id"], dump(spec)))
        return spec
    raise ValueError("Unknown pilot operation")
