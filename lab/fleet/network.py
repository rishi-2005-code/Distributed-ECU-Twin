"""Authenticated one-way plant summaries and defensive event monitoring."""

import hmac
import json
import secrets
import ssl
import time
from collections import Counter
from http.client import HTTPSConnection
from urllib.parse import urlsplit

from .analysis import number
from .edge import mac
from .store import code, count, dump

STATES = {"Normal", "Inspect", "Urgent", "Learning", "Idle", "Check sensor", "Offline"}


def enroll(s, site, revoke=False):
    if s.demo:
        raise ValueError("Cloud identities require a site database")
    site = code(site)
    secret = secrets.token_hex(32)
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        if revoke:
            if not s.sql("DELETE FROM peers WHERE site=?", (site,)).rowcount:
                raise ValueError("Unknown site")
        else:
            s.sql("INSERT INTO peers VALUES(?,?,0,NULL)", (site, secret))
        s.log("host", "remove-peer" if revoke else "add-peer", detail=site)
    return dict(site=site, revoked=True) if revoke else dict(site=site, secret=secret)


def snapshot(s, site):
    if s.demo:
        raise ValueError("Synthetic sites cannot publish")
    v = s.call("fleet")
    assets = {a["id"]: a for a in v["assets"] if a["site"] == code(site)}
    if not assets:
        raise ValueError("No assets at site")
    return dict(
        site=site,
        t=int(time.time()),
        counts=dict(
            Counter(
                "Offline" if a["stale"] else a["condition"]["state"]
                for a in assets.values()
            )
        ),
        kwh=round(sum(a["energy"]["kwh"] for a in assets.values()), 4),
        pending=sum(
            j["status"] not in ("Dismissed", "Closed") and j["asset"] in assets
            for j in v["jobs"]
        ),
    )


def receive(s, name, signature, body):
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        row = s.one("SELECT * FROM peers WHERE site=?", (code(name),), False)
        if (
            s.demo
            or not row
            or not hmac.compare_digest(mac(row["secret"], body), signature)
        ):
            raise PermissionError("Site identity rejected")
        v = json.loads(body)
        if (
            not isinstance(v, dict)
            or set(v) != {"site", "t", "counts", "kwh", "pending"}
            or v["site"] != name
        ):
            raise ValueError("Expected aggregate data for the authenticated site")
        t = v["t"]
        if type(t) is not int:
            raise ValueError("Expected whole UTC seconds")
        count(v["pending"])
        number(v["kwh"])
        counts = v["counts"]
        if (
            not isinstance(counts, dict)
            or not set(counts) <= STATES
            or not 0 < sum(count(n) for n in counts.values()) <= 10000000
        ):
            raise ValueError("Invalid machine counts")
        if t <= row["last"] or not -10 <= time.time() - t <= 300:
            raise ValueError("Stale or repeated site report")
        s.sql("UPDATE peers SET last=?,summary=? WHERE site=?", (t, dump(v), name))
        s.log("cloud", "summary", detail=name)
    return b"OK"


def publish(s, site, url, secret, ca=None):
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or not u.hostname
        or u.username
        or u.password
        or u.path != "/sites"
        or u.query
        or u.fragment
    ):
        raise ValueError("Use a configured HTTPS /sites collector")
    if len(secret) != 64:
        raise ValueError("Expected a site-specific key")
    body = dump(snapshot(s, site)).encode()
    conn = HTTPSConnection(
        u.hostname,
        u.port or 443,
        timeout=10,
        context=ssl.create_default_context(cafile=ca),
    )
    try:
        conn.request(
            "POST",
            "/sites",
            body,
            {
                "Content-Type": "application/json",
                "X-Site": site,
                "X-MAC": mac(secret, body),
            },
        )
        r = conn.getresponse()
        reply = r.read(512)
        if r.status != 200 or reply != b"OK":
            raise ValueError("Site update was not acknowledged")
        return {"accepted": site}
    finally:
        conn.close()


def alerts(s):
    peers = []
    now = int(time.time())
    for r in s.many("SELECT site,last,summary FROM peers ORDER BY site"):
        data = (
            json.loads(r["summary"])
            if r["summary"]
            else dict(site=r["site"], t=0, counts={}, kwh=None, pending=None)
        )
        peers.append(dict(**data, expired=now - r["last"] > 900))
    rows = s.many(
        """SELECT action,count(*) events,MAX(t) last FROM journal WHERE t>?
        AND action IN ('denied','blocked-device','blocked-site','invalid-device','invalid-site','link-lost','disable','revoke','restore')
        GROUP BY action ORDER BY last DESC""",
        (now - 900,),
    )
    for r in rows:
        r["review"] = r["events"] >= 3 or r["action"] in (
            "disable",
            "restore",
            "revoke",
        )
    return dict(peers=peers, events=rows, window_min=15)


def record_rejection(s, kind, reason):
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        # Do not put request bodies, credentials or user-controlled identifiers in the log.
        s.log(
            "collector",
            ("blocked-" if isinstance(reason, PermissionError) else "invalid-") + kind,
        )
