"""Authenticated recorder transport, durable forward queue and host-verified A/B releases."""

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import time
from http.client import HTTPSConnection
from urllib.parse import urlsplit

from cryptography.hazmat.primitives import serialization

from ..release import verify
from .store import code, count, dump


def mac(secret, data):
    return hmac.new(bytes.fromhex(secret), data, hashlib.sha256).hexdigest()


def pair(s, device, asset, version, rotate=False):
    if s.demo:
        raise ValueError("No device connections in demo mode")
    secret = secrets.token_hex(32)
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        s.asset(asset)
        if rotate:
            old = s.one(
                "SELECT * FROM devices WHERE id=? AND asset=?", (code(device), asset)
            )
            if old["enabled"] or old["version"] > version:
                raise ValueError("Disable first and check installed version")
            s.sql("DELETE FROM releases WHERE device=?", (device,))
            s.sql("DELETE FROM devices WHERE id=?", (device,))
        s.sql(
            "INSERT INTO devices VALUES(?,?,?,?,?,?,1)",
            (code(device), asset, secret, 0, count(version), 0),
        )
        s.log("host", "pair", asset, device)
    return secret


def stage(s, device, image, sbom, key, bundle):
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        row = s.one("SELECT * FROM devices WHERE id=? AND enabled=1", (device,))
        public = serialization.load_pem_public_key(key.read_bytes())
        fields = verify(
            image,
            "wireless",
            row["version"],
            sbom,
            public,
            json.loads(bundle.read_text()),
        )
        blob = image.read_bytes()
        if (
            hashlib.sha256(blob).hexdigest() != fields["sha256"]
            or not 0 < fields["version"] <= 2147483647
            or len(blob) > 0x140000
            or blob[0] != 0xE9
        ):
            raise ValueError("Unsupported ESP32 image")
        s.sql(
            "INSERT OR REPLACE INTO releases VALUES(?,?,?,?,?,'Staged')",
            (device, fields["version"], fields["sha256"], dump(fields), blob),
        )
        s.log("host", "stage", row["asset"], fields)
    return fields


def authorize(s, device, version):
    with s.lock, s.db:
        if not s.sql(
            "UPDATE releases SET state='Approved' WHERE device=? AND state='Staged' AND version=?",
            (device, version),
        ).rowcount:
            raise ValueError("Stage this exact version first")
        s.log("host", "authorize", detail=[device, version])


def receive(s, device, signature, body):
    """Idempotent POST. The signed timestamp is the end of a non-overlapping measurement."""
    if s.demo or len(body) > 8192:
        raise PermissionError("Collector unavailable")
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        d = s.one(
            "SELECT * FROM devices WHERE id=? AND enabled=1", (code(device),), False
        )
        if not d or not hmac.compare_digest(mac(d["secret"], body), signature):
            raise PermissionError("Unknown identity")
        p = json.loads(body)
        t = p["t"]
        now = int(time.time())
        retention = int(os.getenv("FLEET_QUEUE_DAYS", "7"))
        if (
            not 1 <= retention <= 31
            or type(t) is not int
            or now - t > retention * 86400
            or t > now + 10
        ):
            raise ValueError("Clock or queue outside allowed window")
        version = count(p["version"])
        from ..water.access import guard

        guard(s, device, version, now)
        uid = hashlib.sha256(device.encode() + b":" + body).hexdigest()
        if p.get("fetch"):
            r = s.one(
                "SELECT * FROM releases WHERE device=? AND version=? AND state='Approved'",
                (device, p["fetch"]),
            )
            if version != d["version"] or version >= r["version"] or now - t > 90:
                raise PermissionError("Update unavailable")
            return r["image"]
        if t <= d["last"]:
            if s.one("SELECT 1 FROM samples WHERE uid=?", (uid,), False):
                return b"OK"
            raise ValueError("Old or conflicting sample")
        if version != d["version"]:
            if (
                version < d["version"]
                or not s.sql(
                    "UPDATE releases SET state='Reported' WHERE device=? AND version=? AND state='Approved'",
                    (device, version),
                ).rowcount
            ):
                raise ValueError("Review firmware identity")
            s.log(device, "firmware-reported", d["asset"], version)
        s.add(d["asset"], t, p["reading"], "edge:" + device, uid)
        s.sql(
            "UPDATE devices SET last=?,version=?,online=? WHERE id=?",
            (t, version, now, device),
        )
        r = s.one(
            "SELECT version,digest FROM releases WHERE device=? AND state='Approved' AND version>?",
            (device, version),
            False,
        )
        if r and now - t <= 60:
            descriptor = f"{device}:{r['version']}:{r['digest']}"
            return (descriptor + ":" + mac(d["secret"], descriptor.encode())).encode()
        return b"OK"


class Spool:
    """Local disk store-and-forward for a recorder gateway. Never overwrite unacknowledged data."""

    def __init__(self, path):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS spool(device TEXT,t INTEGER,payload BLOB,PRIMARY KEY(device,t))"
        )

    def put(self, device, t, version, point):
        from .analysis import reading

        reading(point)
        if type(t) is not int or t <= 0:
            raise ValueError("UTC second required")
        payload = dump(dict(t=t, version=count(version), reading=point)).encode()
        with self.db:
            inserted = self.db.execute(
                "INSERT OR IGNORE INTO spool VALUES(?,?,?)", (code(device), t, payload)
            ).rowcount
            if (
                not inserted
                and self.db.execute(
                    "SELECT payload FROM spool WHERE device=? AND t=?", (device, t)
                ).fetchone()[0]
                != payload
            ):
                raise ValueError("Conflicting queued snapshot")
            return bool(inserted)

    def send(self, device, secret, url, context=None, limit=1000):
        u = urlsplit(url)
        if (
            u.scheme != "https"
            or not u.hostname
            or u.username
            or u.password
            or u.query
            or u.fragment
        ):
            raise ValueError("Expected HTTPS collector URL")
        sent = 0
        for t, body in self.db.execute(
            "SELECT t,payload FROM spool WHERE device=? ORDER BY t LIMIT ?",
            (code(device), count(limit)),
        ).fetchall():
            h = HTTPSConnection(u.hostname, u.port or 443, timeout=10, context=context)
            try:
                h.request(
                    "POST",
                    u.path or "/edge",
                    body,
                    {
                        "X-Device": device,
                        "X-MAC": mac(secret, body),
                        "Content-Type": "application/json",
                    },
                )
                r = h.getresponse()
                if r.status != 200:
                    raise RuntimeError("Gateway upload rejected. Kept queued.")
                if r.read(512) != b"OK":
                    raise RuntimeError("Review pending device update")
            finally:
                h.close()
            with self.db:
                self.db.execute("DELETE FROM spool WHERE device=? AND t=?", (device, t))
            sent += 1
        return dict(sent=sent)
