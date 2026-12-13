"""Minimal technician pack, one-use receipts and optimistic conflict detection."""

import secrets
import time

from .store import code, sha


def installation(s):
    return s.one("SELECT value FROM config WHERE name='installation'")["value"]


def reset_installation(s):
    s.sql(
        "INSERT OR REPLACE INTO config VALUES('installation',?)",
        (secrets.token_hex(16),),
    )


def pack(s, actor):
    jobs = []
    for j in s.jobs():
        if j["source"] == "watchdog" or not (
            j["status"] == "Review"
            or (j["status"] == "Scheduled" and j["tech"] == actor)
        ):
            continue
        a = s.asset(j["asset"])
        jobs.append(
            dict(
                id=j["id"],
                asset=j["asset"],
                name=a["name"],
                site=a["site"],
                line=a["line"],
                status=j["status"],
                cause=j["cause"],
                part=j["part"],
                scheduled=j.get("scheduled"),
                revision=sha(s.job(j["asset"], j["id"])),
            )
        )
    return dict(
        owner=actor, installation=installation(s), t=int(time.time()), jobs=jobs
    )


def sync(s, p, actor):
    if p["owner"] != actor or p["installation"] != installation(s):
        raise PermissionError("Use the original account and installation")
    tag = code(p["token"])
    old = s.one(
        "SELECT digest FROM receipts WHERE actor=? AND tag=?", (actor, tag), False
    )
    if old:
        if old["digest"] != sha(p):
            raise ValueError("Receipt conflict")
        return {"result": "already accepted"}
    if p["action"] not in ("repair", "inspect"):
        raise ValueError(
            "Only inspections and completed repair notes can be synchronized"
        )
    if type(p["job"]) is not int or sha(s.job(p["asset"], p["job"])) != p["revision"]:
        raise ValueError(
            "Order changed. Keep your note and review the current order online."
        )
    s.transition(p["asset"], p, actor, p["action"])
    s.sql("INSERT INTO receipts VALUES(?,?,?)", (actor, tag, sha(p)))
    return {"result": "accepted"}
