"""Explicit host-only OAuth delivery and status reconciliation through a site adapter."""

import base64
import json
import os
import time
from http.client import HTTPSConnection
from urllib.parse import quote_plus, urlencode, urlsplit

from ..fleet.services import dispatch_order
from ..fleet.store import count, note, sha


def endpoint(url):
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or not u.hostname
        or u.username is not None
        or u.query
        or u.fragment
    ):
        raise ValueError("Approved HTTPS endpoint required")
    return u


def request(url, method, headers, body=None, query="", transport=HTTPSConnection):
    u = endpoint(url)
    conn = transport(u.hostname, u.port or 443, timeout=12)
    try:
        conn.request(method, (u.path or "/") + query, body, headers)
        res = conn.getresponse()
        if res.status != 200:
            raise RuntimeError("Check ERP authorization or adapter status")
        data = res.read(65537)
        if len(data) > 65536:
            raise ValueError("Unexpected response size")
        return json.loads(data)
    finally:
        conn.close()


def receive(s, item, data):
    if s.demo:
        raise PermissionError("Use a site database")
    status = data["status"]
    t = data["updated"]
    if (
        status not in ("Open", "Assigned", "In progress", "Completed", "Cancelled")
        or type(t) is not int
        or not 0 < t <= time.time() + 5
    ):
        raise ValueError("Check work order state and timestamp")
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        row = s.one(
            "SELECT o.reference,j.asset FROM outgoing o JOIN jobs j ON j.id=o.job WHERE o.id=? AND o.state='Delivered'",
            (count(item),),
        )
        if row["reference"] != data["reference"]:
            raise ValueError("External ID mismatch")
        prev = s.one("SELECT * FROM remote_jobs WHERE item=?", (item,), False)
        record = dict(reference=row["reference"], status=status, updated=t)
        digest = sha(record)
        if prev:
            if prev["digest"] == digest:
                return dict(duplicate=True, **record)
            if t <= prev["updated"] or prev["status"] in ("Cancelled", "Completed"):
                raise ValueError("Conflicting external update")
        s.sql(
            "INSERT OR REPLACE INTO remote_jobs VALUES(?,?,?,?)",
            (item, status, t, digest),
        )
        s.log("erp-adapter", "erp-status", row["asset"], dict(item=item, digest=digest))
        return record


def exchange(s, cfg, item, send=False, transport=HTTPSConnection):
    if s.demo:
        raise PermissionError("Site orders only")
    row = s.one(
        "SELECT provider,reference,state FROM outgoing WHERE id=?", (count(item),)
    )
    if cfg["provider"] != row["provider"] or row["state"] != (
        "Queued" if send else "Delivered"
    ):
        raise ValueError("Check adapter and delivery state")
    url = cfg["orders"] if send else cfg["status"]
    endpoint(url)
    secret = ":".join(
        quote_plus(os.environ[n]) for n in ("NT_CLIENT_ID", "NT_CLIENT_SECRET")
    )
    auth = base64.b64encode(secret.encode()).decode()
    obj = request(
        cfg["token"],
        "POST",
        {
            "Authorization": "Basic " + auth,
            "Content-Type": "application/x-www-form-urlencoded",
        },
        urlencode(dict(grant_type="client_credentials", scope=note(cfg["scope"]))),
        transport=transport,
    )
    if obj["token_type"].lower() != "bearer":
        raise ValueError("Bearer token required")
    headers = {"Authorization": "Bearer " + note(obj["access_token"], 16384)}
    if send:
        return dispatch_order(s, item, url, headers, {}, "erp-adapter", transport)
    record = request(
        url,
        "GET",
        headers,
        query="?" + urlencode(dict(reference=row["reference"])),
        transport=transport,
    )
    return receive(s, item, record)
