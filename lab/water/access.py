"""Site lifecycle policy and deliberately narrow OEM read access."""

import hashlib
import json
import secrets
import time

from ..fleet.store import code, count, dump, note
from ..works import items, whole
from ..works.service import terms

SCHEMA = """
CREATE TABLE IF NOT EXISTS lifecycle(device TEXT PRIMARY KEY, floor INTEGER, expires INTEGER, held TEXT, reason TEXT);
CREATE TABLE IF NOT EXISTS partners(client TEXT PRIMARY KEY, tenant TEXT, site TEXT, grants TEXT, digest TEXT UNIQUE, expires INTEGER, revoked INTEGER);
"""


def guard(s, device, version, now):
    r = s.one("SELECT * FROM lifecycle WHERE device=?", (device,), False)
    if r and (r["held"] or now >= r["expires"] or version < r["floor"]):
        raise PermissionError("Device held, expired or below approved release")


def devices(s):
    rows = s.many("""SELECT id,asset,version,enabled,online,floor,expires,held,reason
                  FROM devices LEFT JOIN lifecycle ON device=id ORDER BY id""")
    now = int(time.time())
    for r in rows:
        if not r["enabled"]:
            state = "Disabled"
        elif r["held"]:
            state = "Quarantined"
        elif not r["expires"]:
            state = "Unmanaged"
        elif r["expires"] <= now:
            state = "Expired"
        elif r["version"] < r["floor"]:
            state = "Below minimum"
        elif r["expires"] - now < 30 * 86400:
            state = "Renew soon"
        else:
            state = "Current"
        r["state"] = state
    return rows


def manage(s, op, p, actor):
    if s.demo:
        raise PermissionError("Site required")
    key = code(p["device"])
    row = s.one("SELECT asset FROM devices WHERE id=?", (key,))
    if row["asset"] != p["asset"]:
        raise ValueError("Check device scope")
    r = s.one("SELECT * FROM lifecycle WHERE device=?", (key,), False)
    if op == "device_policy":
        floor = count(p["floor"])
        if r and floor < r["floor"]:
            raise ValueError("Rollback prohibited")
        now = int(time.time())
        expiry = whole(p["expires"], now + 1, now + 366 * 86400)
        s.sql(
            """INSERT INTO lifecycle VALUES(?,?,?,NULL,NULL) ON CONFLICT(device)
                 DO UPDATE SET floor=excluded.floor,expires=excluded.expires""",
            (key, floor, expiry),
        )
    elif op == "quarantine":
        if r and r["held"]:
            raise ValueError("Already quarantined")
        s.sql(
            """INSERT INTO lifecycle VALUES(?,0,0,?,?) ON CONFLICT(device)
                 DO UPDATE SET held=excluded.held,reason=excluded.reason""",
            (key, actor, note(p["reason"])),
        )
    else:
        if not r or not r["held"] or r["held"] == actor:
            raise PermissionError("Separate administrator required")
        s.sql(
            "UPDATE lifecycle SET held=NULL,reason=? WHERE device=?",
            (note(p["reason"]), key),
        )
    return next(d for d in devices(s) if d["id"] == key)


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def tenant(s):
    r = s.one("SELECT value FROM config WHERE name='tenant'", required=False)
    plan = terms(s)
    if (
        s.demo
        or not r
        or not plan
        or not plan["active"]
        or plan["registered"] > plan["seats"]
    ):
        raise PermissionError("Active isolated tenant required")
    return r["value"]


def grant(s, p):
    org = tenant(s)
    partner = code(p["client"])
    site = code(p["site"])
    grants = {}
    for r in items(p["assets"], 1, 250):
        a = code(r["asset"])
        external = code(r["external"])
        if external in grants or a in grants.values() or s.asset(a)["site"] != site:
            raise ValueError("Unique equipment IDs in one site required")
        grants[external] = a
    now = int(time.time())
    expires = whole(p["expires"], now + 1, now + 90 * 86400)
    token = "nt1_" + secrets.token_urlsafe(32)
    s.sql(
        "INSERT OR REPLACE INTO partners VALUES(?,?,?,?,?,?,0)",
        (partner, org, site, dump(grants), digest(token), expires),
    )
    return dict(client=partner, token=token, expires=expires)


def revoke(s, p):
    if not s.sql(
        "UPDATE partners SET revoked=1 WHERE client=? AND revoked=0",
        (code(p["client"]),),
    ).rowcount:
        raise ValueError("No active client")
    return dict(revoked=True)


def feed(s, authorization, cursor="", limit=20):
    if not authorization.startswith("Bearer nt1_"):
        raise PermissionError("OEM token required")
    token = authorization[7:]
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        org = tenant(s)
        r = s.one(
            "SELECT * FROM partners WHERE tenant=? AND digest=? AND expires>? AND revoked=0",
            (org, digest(token), int(time.time())),
            False,
        )
        if not r:
            raise PermissionError("Invalid grant")
        scope = json.loads(r["grants"])
        if cursor and cursor not in scope:
            raise ValueError("Unknown cursor")
        keys = [k for k in sorted(scope) if k > cursor]
        records = []
        for name in keys[: whole(limit, 1, 50)]:
            asset = scope[name]
            meta = s.asset(asset)
            if meta["site"] != r["site"]:
                raise PermissionError("Grant out of date")
            x = s.recent(asset, 1)
            state = "Offline"
            if x:
                row = x[0]
                if row["x"]["flags"]:
                    state = "Invalid"
                elif time.time() - row["t"] > 3 * meta.get("expected_seconds", 3600):
                    state = "Stale"
                else:
                    state = row["result"]["state"]
            records.append(
                dict(
                    equipment=name,
                    state=state,
                    last=x[0]["t"] if x else None,
                    open_orders=s.one(
                        "SELECT COUNT(*) AS n FROM jobs WHERE asset=? AND state NOT IN ('Closed','Dismissed')",
                        (asset,),
                    )["n"],
                )
            )
        s.log(r["client"], "oem-read", detail=dict(count=len(records), cursor=cursor))
        return dict(
            schema="nt.equipment.v1",
            equipment=records,
            next=keys[limit - 1] if len(keys) > limit else None,
        )
