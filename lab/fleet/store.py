"""One site operator console per database. All trusted writes are transactional."""

import hashlib
import json
import re
import sqlite3
import threading
import time
from collections import Counter
from math import ceil as math_ceil
from pathlib import Path

from . import analysis as ai
from . import reliability


def dump(data):
    return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":"))


def sha(data):
    return hashlib.sha256(dump(data).encode()).hexdigest()


def code(s):
    if not isinstance(s, str) or not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9._-]{0,62}", s):
        raise ValueError("Use a short identifier")
    return s


def note(s, n=180):
    if not isinstance(s, str) or not 1 <= len(s.strip()) <= n:
        raise ValueError("Missing or oversized text")
    return s.strip()


def count(n):
    if type(n) is not int or not 0 <= n <= 1e7:
        raise ValueError("Use nonnegative whole units")
    return n


SCHEMA = """
CREATE TABLE IF NOT EXISTS evidence(asset TEXT,t INTEGER,kind TEXT,digest TEXT UNIQUE,reference TEXT,result TEXT,PRIMARY KEY(asset,kind,t));
CREATE TABLE IF NOT EXISTS peers(site TEXT PRIMARY KEY,secret TEXT,last INTEGER,summary TEXT);
CREATE TABLE IF NOT EXISTS receipts(actor TEXT,tag TEXT,digest TEXT,PRIMARY KEY(actor,tag));
CREATE TABLE IF NOT EXISTS shifts(site TEXT,line TEXT,start REAL,end INTEGER,body TEXT,PRIMARY KEY(site,line,end));
CREATE TABLE IF NOT EXISTS assets(id TEXT PRIMARY KEY,meta TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS samples(asset TEXT,t INTEGER,source TEXT,point TEXT,result TEXT,uid TEXT UNIQUE, PRIMARY KEY(asset,t));
CREATE TABLE IF NOT EXISTS models(id INTEGER PRIMARY KEY,asset TEXT,band TEXT,model TEXT,state TEXT,source TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS active ON models(asset,band) WHERE state='active';
CREATE TABLE IF NOT EXISTS histories(id TEXT PRIMARY KEY,family TEXT,hours REAL,failed INTEGER);
CREATE TABLE IF NOT EXISTS parts(site TEXT,sku TEXT,qty INTEGER,lead INTEGER,reserve INTEGER, PRIMARY KEY(site,sku));
CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY,asset TEXT,state TEXT,body TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS pending_cause ON jobs(asset,json_extract(body,'$.cause')) WHERE state NOT IN ('Closed','Dismissed');
DROP INDEX IF EXISTS pending;
CREATE TABLE IF NOT EXISTS landmarks(id TEXT PRIMARY KEY,at_hours REAL,condition TEXT);
CREATE INDEX IF NOT EXISTS risk_strata ON landmarks(condition,at_hours);
CREATE INDEX IF NOT EXISTS risk_peers ON histories(family,hours);
CREATE TABLE IF NOT EXISTS manuals(id TEXT PRIMARY KEY,asset TEXT,title TEXT,body TEXT);
CREATE TABLE IF NOT EXISTS journal(id INTEGER PRIMARY KEY,t INTEGER,actor TEXT,action TEXT,asset TEXT,detail TEXT,prev TEXT,digest TEXT);
CREATE TABLE IF NOT EXISTS outgoing(id INTEGER PRIMARY KEY,job INTEGER,provider TEXT,payload TEXT,state TEXT,reference TEXT, UNIQUE(job,provider));
CREATE TABLE IF NOT EXISTS devices(id TEXT PRIMARY KEY,asset TEXT UNIQUE,secret TEXT,last INTEGER,version INTEGER,online INTEGER,enabled INTEGER);
CREATE TABLE IF NOT EXISTS releases(device TEXT PRIMARY KEY,version INTEGER,digest TEXT,meta TEXT,image BLOB,state TEXT);
CREATE TABLE IF NOT EXISTS users(name TEXT PRIMARY KEY,role TEXT,salt TEXT,verifier TEXT,seed TEXT,last INTEGER);
CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY,name TEXT,until INTEGER);
CREATE TABLE IF NOT EXISTS config(name TEXT PRIMARY KEY,value TEXT);
INSERT OR IGNORE INTO config(name,value) VALUES('installation',lower(hex(randomblob(16))));
"""
READ = {
    "fleet",
    "passport",
    "scenario",
    "optimize",
    "ask",
    "inventory",
    "audit",
    "pilot",
    "plan",
    "export",
    "devices",
    "queue",
    "network",
    "report",
    "operations",
    "allocation",
    "plant",
    "neuro",
    "industry",
    "comparison",
    "engineering",
    "water",
    "water_plan",
    "review_status",
}
ACCESS = {
    "viewer": READ,
    "technician": READ | {"label", "repair", "verify", "inspect", "field", "sync"},
    "engineer": READ
    | {
        "inspect",
        "label",
        "decide_label",
        "incident",
        "learn",
        "book_plan",
        "quarantine",
        "attach_study",
        "claim",
        "field",
        "sync",
        "approve",
        "book",
        "production",
        "demand",
        "dismiss",
        "reserve",
        "propose",
        "confirm",
        "restock",
        "schedule",
        "register",
        "ingest",
        "proof",
        "nameplate",
        "transfer",
        "manual",
        "pool",
        "enqueue",
        "cohort",
        "reconcile",
        "repair",
        "verify",
    },
}


class Store:
    def __init__(self, path=":memory:", demo=False):
        if str(path) != ":memory:":
            path = Path(path)
            path.parent.mkdir(parents=True, exist_ok=True)
            if not path.exists():
                path.touch(mode=0o600)
        self.db = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self.db.row_factory = sqlite3.Row
        self.lock = threading.RLock()
        self.demo = demo
        from ..pilot.ledger import SCHEMA as PROOFS
        from ..water.service import SCHEMA as WATER
        from ..works.service import SCHEMA as ENGINEERING

        self.db.executescript(SCHEMA + PROOFS + ENGINEERING + WATER)
        with self.db:
            self.sql(
                "INSERT OR IGNORE INTO config VALUES('origin',?)",
                ("demo" if demo else "site",),
            )
            if self.one("SELECT value FROM config WHERE name='origin'")["value"] != (
                "demo" if demo else "site"
            ):
                raise ValueError("Keep demonstration and site databases separate")

            from ..pilot.tenants import bind

            bind(self)

    def sql(self, q, args=()):
        return self.db.execute(q, args)

    def many(self, q, args=()):
        return [dict(r) for r in self.sql(q, args)]

    def one(self, q, args=(), required=True):
        r = self.sql(q, args).fetchone()
        if required and r is None:
            raise ValueError("Record not found")
        return dict(r) if r else None

    def log(self, who, op, asset="", detail=None):
        last = self.one(
            "SELECT digest FROM journal ORDER BY id DESC LIMIT 1", required=False
        )
        data = [
            int(time.time()),
            who,
            op,
            asset,
            dump(detail),
            last["digest"] if last else "genesis",
        ]
        self.sql(
            "INSERT INTO journal(t,actor,action,asset,detail,prev,digest) VALUES(?,?,?,?,?,?,?)",
            data + [sha(data)],
        )

    def audit(self):
        prev = "genesis"
        for r in self.sql("SELECT * FROM journal ORDER BY id"):
            if r["prev"] != prev or sha(list(r)[1:-1]) != r["digest"]:
                raise ValueError("Audit chain changed")
            prev = r["digest"]
        return dict(
            head=prev,
            entries=self.many("SELECT * FROM journal ORDER BY id DESC LIMIT 80"),
        )

    def asset(self, key):
        return json.loads(
            self.one("SELECT meta FROM assets WHERE id=?", (code(key),))["meta"]
        )

    def register(self, p):
        info = {k: code(p[k]) for k in ("id", "site", "family")}
        info.update(
            registered=int(time.time()),
            name=note(p["name"]),
            kind=code(p.get("kind", "motor")),
            line=code(p.get("line", "Line-1")),
            installed=note(p.get("installed", "Unknown")),
            serial=note(p.get("serial", "Unknown")),
        )
        for key in (
            "tariff",
            "carbon",
            "target_kwh_m3",
            "downtime_inr_h",
            "repair_inr",
            "outage_h",
            "criticality",
            "expected_seconds",
        ):
            if p.get(key) is not None:
                if key == "expected_seconds":
                    info[key] = ai.number(p[key], 1, 86400)
                elif key == "outage_h":
                    info[key] = ai.number(p[key], 0, 8760)
                elif key == "criticality":
                    info[key] = ai.number(p[key], 1, 5)
                else:
                    info[key] = ai.number(p[key])
        self.sql("INSERT INTO assets VALUES(?,?)", (info["id"], dump(info)))
        return info

    def recent(self, key, n=100):
        return [
            dict(
                t=r["t"],
                source=r["source"],
                x=json.loads(r["point"]),
                result=json.loads(r["result"]),
            )
            for r in reversed(
                self.many(
                    "SELECT * FROM samples WHERE asset=? ORDER BY t DESC LIMIT ?",
                    (key, n),
                )
            )
        ]

    def model(self, key, band):
        m = self.one(
            "SELECT * FROM models WHERE asset=? AND band=? AND state='active'",
            (key, band),
            False,
        )
        return dict(**json.loads(m["model"]), version=m["id"]) if m else None

    def propose(self, key, source="local", model=None):
        a = self.asset(key)
        if model is None:
            readings = self.recent(key, 500)
            if not readings:
                raise ValueError("No readings")
            band = ai.mode(readings[-1]["x"])
            healthy = [
                r["x"]
                for r in readings
                if ai.mode(r["x"]) == band
                and r["result"]["state"] in ("Normal", "Learning")
            ]
            model = ai.fit(healthy[-60:])
        m = self.sql(
            "INSERT INTO models(asset,band,model,state,source) VALUES(?,?,?,'candidate',?)",
            (a["id"], model["mode"], dump(model), source),
        )
        return dict(id=m.lastrowid, model=model)

    def confirm(self, key, version):
        m = self.one(
            "SELECT * FROM models WHERE id=? AND asset=? AND state!='active'",
            (version, key),
        )
        self.sql(
            "UPDATE models SET state='archived' WHERE asset=? AND band=? AND state='active'",
            (key, m["band"]),
        )
        self.sql("UPDATE models SET state='active' WHERE id=?", (version,))
        return dict(active=version)

    def add(self, key, t, point, source, uid=None):
        a = self.asset(key)
        x = ai.reading(point)
        if type(t) is not int or t <= 0 or t > time.time() + 60:
            raise ValueError("Expected a UTC end time in epoch seconds")
        prev = self.recent(key, 8)
        if prev and (t <= prev[-1]["t"] or t - prev[-1]["t"] + 1e-6 < x["seconds"]):
            raise ValueError("Reading overlaps or is out of order")
        last_known = (
            self.one(
                "SELECT json_extract(point,'$.hours') AS h FROM samples WHERE asset=? AND json_extract(point,'$.hours') IS NOT NULL ORDER BY t DESC LIMIT 1",
                (key,),
                False,
            )
            if "hours" in x
            else None
        )
        if last_known and x["hours"] < last_known["h"]:
            raise ValueError("Use a fresh asset ID after a counter reset")
        reason = ai.quality(x, [r["x"] for r in prev])
        if reason:
            x["flags"] = x["flags"] or 256
        band = ai.mode(x)
        baseline = self.model(key, band)
        result = ai.diagnosis(x, baseline, reason)
        result["version"] = baseline["version"] if baseline else None
        result["mode"] = band
        if result["state"] == "Learning":
            result = reliability.transfer(self, key, x, band) or result
        self.sql(
            "INSERT INTO samples VALUES(?,?,?,?,?,?)",
            (key, t, source, dump(x), dump(result), uid),
        )
        if (
            not self.demo
            and result["state"] in ("Learning", "Normal")
            and not self.one(
                "SELECT 1 FROM models WHERE asset=? AND band=? AND state='candidate'",
                (key, band),
                False,
            )
        ):
            # Only prepare a candidate. An engineer must review and activate it.
            size = 6 if result["state"] == "Learning" else 30
            group = self.recent(key, size)
            if len(group) == size and all(
                r["result"]["mode"] == band
                and r["result"]["state"] == result["state"]
                and r["result"].get("version") == result["version"]
                for r in group
            ):
                candidate = self.propose(key, model=ai.fit([r["x"] for r in group]))
                self.log(
                    "analytics",
                    "candidate",
                    key,
                    {"id": candidate["id"], "count": size},
                )
        reliability.restore_link(self, key, t, a.get("expected_seconds"))
        # A single bad channel pauses inference immediately. Require two consistent anomaly windows.
        sustained = (
            prev
            and prev[-1]["result"]["state"] in ("Urgent", "Inspect")
            and result["causes"]
            and prev[-1]["result"]["causes"][0]["part"] == result["causes"][0]["part"]
            and t - prev[-1]["t"]
            <= max(3 * a.get("expected_seconds", 3600), 2 * x["seconds"])
        )
        if reason or (sustained and result["state"] in ("Urgent", "Inspect")):
            cause = result["causes"][0]
            body = dict(
                created=t,
                source=source,
                part=cause["part"],
                cause=cause["label"],
                state=result["state"],
                before=x,
                note=cause["note"],
                history=[],
            )
            self.open_job(key, body)
        return result

    def open_job(self, key, body):
        return self.sql(
            "INSERT OR IGNORE INTO jobs(asset,state,body) VALUES(?,'Review',?)",
            (key, dump(body)),
        ).rowcount

    def job(self, key, job):
        r = self.one("SELECT * FROM jobs WHERE id=? AND asset=?", (job, key))
        return dict(id=r["id"], status=r["state"], **json.loads(r["body"]))

    def jobs(self, key=None):
        q = (
            "SELECT * FROM jobs"
            + (" WHERE asset=?" if key else "")
            + " ORDER BY id DESC"
        )
        return [
            dict(
                id=r["id"], asset=r["asset"], status=r["state"], **json.loads(r["body"])
            )
            for r in self.sql(q, (key,) if key else ())
        ]

    def plan(self, key, start=None, tech=None):
        a = self.asset(key)
        now = int(time.time())
        if start is not None:
            if type(start) is not int or start < now:
                raise ValueError("Choose a future maintenance window")
            stamp = start
        else:
            # Daily site service window in UTC, configurable per site.
            r = self.one(
                "SELECT value FROM config WHERE name=?", ("window:" + a["site"],), False
            )
            stamp = now // 86400 * 86400 + (int(r["value"]) if r else 2) * 3600
            if stamp < now:
                stamp += 86400
        duration = int(3600 * max(0.25, a.get("outage_h", 1)))
        busy = [
            j
            for j in self.jobs()
            if j["status"] == "Scheduled"
            and (not tech or j["tech"] == tech or j["asset"] == key)
        ]
        for _ in range(60):
            if not any(
                j["scheduled"] < stamp + duration and j["end"] > stamp for j in busy
            ):
                return dict(scheduled=stamp, end=stamp + duration)
            if start is not None:
                break
            stamp += 86400
        raise ValueError("No available window for this technician")

    def transition(self, key, p, actor, op):
        job = self.job(key, p["job"])
        if job.get("source") == "watchdog":
            raise ValueError(
                "The watchdog closes this event after three timely packets"
            )
        status = job.pop("status")
        jid = job.pop("id")
        a = self.asset(key)
        if op == "inspect" and status == "Review":
            job.update(inspection=note(p["text"], 1000), confirmed=p["confirmed"])
            if type(p["confirmed"]) is not bool:
                raise ValueError("Record the inspection outcome")
        elif op == "dismiss" and status == "Review":
            status = "Dismissed"
            job["reason"] = note(p["text"])
        elif op == "approve" and status == "Review":
            tech = code(p["tech"])
            if not job.get("confirmed"):
                raise ValueError("Confirm findings before approval")
            if not self.demo and not self.one(
                "SELECT name FROM users WHERE name=? AND role IN ('technician','engineer','admin')",
                (tech,),
                False,
            ):
                raise ValueError(
                    "Choose an enrolled technician, engineer or administrator"
                )
            job.update(
                approved_by=actor,
                fault_confirmed=True,
                tech=tech,
                **self.plan(key, p.get("start"), tech),
            )
            job["part"] = code(p.get("part", job["part"]))
            job["needs_part"] = p.get("needs_part", job["source"] != "evidence")
            if type(job["needs_part"]) is not bool:
                raise ValueError("Specify parts requirement")
            status = "Awaiting parts" if job["needs_part"] else "Scheduled"
        elif op == "reserve" and status == "Awaiting parts":
            pass
        elif op == "repair" and status == "Scheduled":
            if job["tech"] != actor and not self.demo:
                raise PermissionError("Assigned technician required")
            job.update(
                repair=note(p["text"], 1000),
                cost=ai.number(p["cost"]),
                completed=int(time.time()),
                after_id=(self.recent(key, 1) or [{"t": 0}])[0]["t"],
            )
            status = "Verify"
        elif op == "verify" and status == "Verify" and job["source"] == "evidence":
            sample = self.one(
                "SELECT * FROM evidence WHERE asset=? AND kind=? ORDER BY t DESC LIMIT 1",
                (key, job["kind"]),
            )
            if (
                sample["t"] <= job["completed"]
                or sample["reference"] != job["reference"]
            ):
                raise ValueError(
                    "Repeat this inspection after repair with the same reference"
                )
            ok = not json.loads(sample["result"])["review"]
            job["verification"] = dict(passed=ok, change={}, digest=sample["digest"])
            status = "Closed" if ok else "Review"
            if not ok:
                job.pop("confirmed", None)
        elif op == "verify" and status == "Verify":
            after = self.recent(key, 3)
            if len(after) != 3 or min(x["t"] - x["x"]["seconds"] for x in after) < max(
                job["completed"], job["after_id"]
            ):
                raise ValueError("Need three new measurements after repair")
            if any(r["result"]["mode"] != ai.mode(job["before"]) for r in after):
                raise ValueError("Compare the same operating point")
            good = all(r["result"]["state"] == "Normal" for r in after)
            job["verification"] = dict(
                passed=good,
                change={
                    k: round(sum(r["x"][k] for r in after) / 3 - job["before"][k], 6)
                    for k in ai.CHANNELS
                },
            )
            status = "Closed" if good else "Review"
            if not good:
                job.pop("confirmed", None)
        else:
            raise ValueError("Invalid maintenance transition")
        if status == "Awaiting parts":
            changed = self.sql(
                "UPDATE parts SET qty=qty-1 WHERE site=? AND sku=? AND qty>0",
                (a["site"], job["part"]),
            ).rowcount
            if changed:
                status = "Scheduled"
            if status == "Scheduled" and (
                op == "reserve" or job["scheduled"] < time.time()
            ):
                # An unreserved slot may have been filled while waiting for stock.
                job.update(self.plan(key, tech=job["tech"]))
        job["history"].append(
            dict(
                action=op,
                by=actor,
                t=int(time.time()),
                status=status,
                details={
                    k: v
                    for k, v in p.items()
                    if k in ("text", "cost", "confirmed", "part")
                },
                verification=job.get("verification") if op == "verify" else None,
            )
        )
        self.sql("UPDATE jobs SET state=?,body=? WHERE id=?", (status, dump(job), jid))
        return self.job(key, jid)

    def inventory(self):
        jobs = self.jobs()
        sites = {
            r["id"]: json.loads(r["meta"])["site"]
            for r in self.sql("SELECT * FROM assets")
        }
        result = []
        parts = {(p["site"], p["sku"]): p for p in self.many("SELECT * FROM parts")}
        for job in jobs:
            if job["part"] == "LINK":
                continue
            site = sites[job["asset"]]
            parts.setdefault(
                (site, job["part"]),
                dict(site=site, sku=job["part"], qty=0, lead=7, reserve=0),
            )
        for (site, sku), p in parts.items():
            matching = [
                j for j in jobs if j["part"] == sku and sites[j["asset"]] == site
            ]
            used = sum(
                j.get("needs_part", False)
                and j.get("completed", 0) > time.time() - 90 * 86400
                for j in matching
            )
            pending = sum(j["status"] == "Awaiting parts" for j in matching)
            expected = math_ceil(used * p["lead"] / 90)
            result.append(
                dict(
                    **p,
                    used_90d=used,
                    waiting=pending,
                    forecast=expected,
                    reorder=max(0, expected + pending + p["reserve"] - p["qty"]),
                )
            )
        return result

    def summary(self, key, detail=False):
        a = self.asset(key)
        latest = self.recent(key, 1)
        x = latest[0]["x"] if latest else {}
        result = (
            latest[0]["result"]
            if latest
            else dict(state="Offline", score=None, causes=[])
        )
        ts = latest[0]["t"] if latest else 0
        stale = (
            not self.demo
            and bool(ts)
            and time.time() - ts > 3 * a.get("expected_seconds", 3600)
        )
        age = None if stale or x.get("flags") else x.get("hours")
        histories, method = reliability.prognosis(
            self, a["family"], age, result["state"]
        )
        risk = ai.survival(histories, age)
        loss = (
            a["downtime_inr_h"] * a["outage_h"] + a["repair_inr"]
            if {"downtime_inr_h", "outage_h", "repair_inr"} <= a.keys()
            else None
        )
        rows = (
            json.loads(r[0])
            for r in self.sql(
                "SELECT point FROM samples WHERE asset=? AND t>? ORDER BY t",
                (key, ts - 30 * 86400),
            )
        )
        report = dict(
            **a,
            reading=x,
            condition=result,
            last=ts,
            stale=stale,
            risk=risk,
            risk_basis=method,
            risk_population=sum(h > age for h, _ in histories)
            if age is not None
            else None,
            median_remaining_h=ai.median_remaining(histories, age),
            loss=loss,
            exposure=round(loss * risk["720"], 2)
            if loss is not None and risk["720"] is not None
            else None,
            energy=ai.energy(rows, a),
        )
        if detail:
            report.update(
                drift=reliability.drift(
                    self.recent(key, 120), self.model(key, result["mode"])
                )
                if latest
                else None,
                evidence=[
                    dict(**r, metrics=json.loads(r["result"]))
                    for r in self.many(
                        "SELECT * FROM evidence WHERE asset=? ORDER BY t DESC LIMIT 24",
                        (key,),
                    )
                ],
                jobs=self.jobs(key),
                observations=self.recent(key, 120),
                models=self.many(
                    "SELECT * FROM models WHERE asset=? ORDER BY id DESC", (key,)
                ),
                events=self.many(
                    "SELECT t,actor,action FROM journal WHERE asset=? ORDER BY id DESC LIMIT 50",
                    (key,),
                ),
            )
        return report

    def fleet(self):
        assets = [
            self.summary(r[0]) for r in self.sql("SELECT id FROM assets ORDER BY id")
        ]
        return dict(
            demo=self.demo,
            assets=assets,
            jobs=self.jobs(),
            inventory=self.inventory(),
            counts=dict(
                Counter(
                    "Offline" if a["stale"] else a["condition"]["state"] for a in assets
                )
            ),
        )

    def call(self, op, p=None, actor="operator", role="admin"):
        if role != "admin" and op not in ACCESS.get(role, set()):
            raise PermissionError("Insufficient role")
        if op == "neuro":
            # CPU-only simulation does not need to lock the site database.
            from ..neuro.commission import commission
            from ..neuro.study import study

            try:
                return dict(**study(**(p or {})), firmware=commission())
            except TypeError as err:
                raise ValueError("Check the plant scenario fields") from err
        if op == "fleet" and not self.demo:
            self.tick()
        with self.lock, self.db:
            self.sql("BEGIN" if op in READ else "BEGIN IMMEDIATE")
            try:
                v = self.dispatch(op, p or {}, actor)
                if op not in READ:
                    self.log(
                        actor,
                        op,
                        (p or {}).get("asset", ""),
                        {"fingerprint": sha(p), "job": (p or {}).get("job")},
                    )
                return v
            except (KeyError, TypeError, sqlite3.IntegrityError, IndexError) as e:
                raise ValueError("Invalid, duplicate or incomplete record") from e

    def tick(self):
        with self.lock, self.db:
            self.sql("BEGIN IMMEDIATE")
            return reliability.watch(self)

    def dispatch(self, op, p, actor):
        from ..water.service import OPS
        from ..water.service import handle as water

        if op in OPS:
            return water(self, op, p, actor)
        k = p.get("asset")
        if op in {
            "engineering",
            "onboard",
            "agreement",
            "incident",
            "label",
            "decide_label",
            "learn",
            "claim",
            "attach_study",
        }:
            from ..works.service import handle as engineering

            return engineering(self, op, p, actor)
        if op in {"industry", "proof", "judge", "transfer", "nameplate", "comparison"}:
            from ..pilot.ledger import handle as pilot_op

            return pilot_op(self, op, p, actor)
        if op in {"operations", "allocation", "book", "production", "demand", "report"}:
            from .operations import handle

            return handle(self, op, p, actor)
        if op == "network":
            from .network import alerts

            return alerts(self)
        if op == "plant":
            from ..line import simulate

            return simulate(**p)
        if op in ("field", "sync"):
            from . import field

            if self.demo:
                raise PermissionError("Use a registered site")
            return (
                field.pack(self, actor) if op == "field" else field.sync(self, p, actor)
            )
        if op == "register":
            return self.register(p)
        if op == "fleet":
            return self.fleet()
        if op == "passport":
            return self.summary(k, True)
        if op == "ingest":
            return self.add(
                k,
                p["t"],
                p["reading"],
                "synthetic" if self.demo else "operator",
                p.get("uid"),
            )
        if op == "inventory":
            return self.inventory()
        if op == "restock":
            self.sql(
                "INSERT INTO parts VALUES(?,?,?,?,?) ON CONFLICT(site,sku) DO UPDATE SET qty=qty+excluded.qty,lead=excluded.lead,reserve=excluded.reserve",
                (
                    code(p["site"]),
                    code(p["sku"]),
                    count(p["qty"]),
                    count(p["lead"]),
                    count(p["reserve"]),
                ),
            )
            return self.inventory()
        if op == "plan":
            return self.plan(k, tech=p.get("tech"))
        if op == "schedule":
            hour = count(p["hour"])
            if hour > 23:
                raise ValueError("Use UTC hour 0–23")
            self.sql(
                "INSERT OR REPLACE INTO config VALUES(?,?)",
                ("window:" + code(p["site"]), hour),
            )
            return {"hour": hour}
        if op in {"inspect", "repair", "verify", "reserve", "dismiss", "approve"}:
            return self.transition(k, p, actor, op)
        if op == "propose":
            return self.propose(k)
        if op == "confirm":
            return self.confirm(k, p["version"])
        if op == "export":
            a = self.asset(k)
            r = self.one(
                "SELECT * FROM models WHERE asset=? AND id=? AND source='local' AND state='active'",
                (k, p["version"]),
            )
            return dict(
                site=a["site"], family=a["family"], model=json.loads(r["model"])
            )
        if op == "pool":
            a = self.asset(k)
            model = ai.pool(p["sites"])
            if a["family"] != p["sites"][0]["family"]:
                raise ValueError("Family mismatch")
            return self.propose(k, "federated", model)
        if op == "cohort":
            for h in p["histories"]:
                if type(h["failed"]) is not bool:
                    raise ValueError("Use a boolean outcome")
                self.sql(
                    "INSERT INTO histories VALUES(?,?,?,?)",
                    (
                        code(h["id"]),
                        code(h["family"]),
                        ai.number(h["hours"], 0.001),
                        h["failed"],
                    ),
                )
                reliability.landmark(self, h)
            return dict(added=len(p["histories"]))
        if op == "audit":
            return self.audit()
        if op == "optimize":
            from .power import optimize

            return optimize(self.summary(k), **p["inputs"])
        if op == "scenario":
            r = self.summary(k)
            if r["stale"]:
                raise ValueError("Reading expired")
            return ai.scenario(r["reading"], r, **p["inputs"])
        from .services import service

        return service(self, op, p, actor)
