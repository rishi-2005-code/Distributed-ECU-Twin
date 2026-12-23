"""Independent review of one completed, accepted observation window."""

import hashlib
import time

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

from ..fleet.store import code, dump, sha
from ..pilot import field, ledger
from ..works import whole

SCHEMA = """
CREATE TABLE IF NOT EXISTS evaluators(asset TEXT PRIMARY KEY, organisation TEXT, public TEXT, enrolled INTEGER);
CREATE TABLE IF NOT EXISTS opinions(asset TEXT, pilot INTEGER, digest TEXT, signature TEXT, issued INTEGER, PRIMARY KEY(asset,pilot));
"""


def enroll(s, p):
    if s.demo:
        raise PermissionError("Site required")
    k = code(p["asset"])
    s.asset(k)
    name = code(p["organisation"])
    raw = bytes.fromhex(p["public"])
    Ed25519PublicKey.from_public_bytes(raw)
    s.sql(
        "INSERT INTO evaluators VALUES(?,?,?,?)", (k, name, raw.hex(), int(time.time()))
    )
    return dict(organisation=name, fingerprint=hashlib.sha256(raw).hexdigest())


def packet(s, k):
    if s.demo:
        raise PermissionError("No demonstration observations")
    s.audit()
    pin = s.one("SELECT * FROM evaluators WHERE asset=?", (k,))
    rows = ledger.records(s, k)
    accepted = [r for r in rows if r["status"] == "Accepted"]
    trial = next((r for r in accepted if r["kind"] == "pilot"), None)
    if not trial:
        raise ValueError("No accepted trial")
    body = trial["body"]
    window = field.window(s, k, rows, body["end"])
    if not window["ready"] or window != body["window"] or window["end"] > time.time():
        raise ValueError("Observation changed")
    if pin["enrolled"] > window["start"]:
        raise ValueError("Enroll evaluator before observations")
    if any(pin["organisation"] in (r["author"], r["reviewer"]) for r in accepted):
        raise PermissionError("Separate assessor identity required")
    stream = hashlib.sha256()
    for r in s.sql(
        "SELECT t,source,point,result,uid FROM samples WHERE asset=? AND t>? AND t<=? ORDER BY t",
        (k, window["start"], window["end"]),
    ):
        stream.update(dump(list(r)).encode() + b"\n")
    savings = []
    for r in accepted:
        if r["kind"] != "meter":
            continue
        meter = r["body"]["meter"]
        claim = next(
            (
                c
                for c in accepted
                if c["id"] == meter["claim"] and c["kind"] == "savings"
            ),
            None,
        )
        if not claim:
            continue
        comparison = claim["body"]["comparison"]
        if comparison["start"] < window["start"] or comparison["end"] > window["end"]:
            continue
        if (
            field.reconcile(
                s,
                k,
                dict(claim=claim["id"], sheet=r["body"]["sheet"]),
                r["author"],
                r["id"],
            )
            != meter
        ):
            raise ValueError("Meter basis changed")
        savings.append(
            dict(
                reference=r["digest"],
                lower_inr=meter["lower_inr"],
                net_inr=meter["net_inr"],
            )
        )
    return dict(
        schema="nt.water.review.v1",
        installation=s.one("SELECT value FROM config WHERE name='installation'")[
            "value"
        ],
        evaluator=pin,
        asset=k,
        pilot=trial["id"],
        evidence=trial["digest"],
        window=window,
        missed=body["missed"],
        downtime_min=body["downtime_min"],
        samples=stream.hexdigest(),
        bench=next(
            (
                dict(
                    raw=r["digest"],
                    profile=r["body"]["profile"],
                    reviewed=r["reviewed"],
                )
                for r in accepted
                if r["kind"] == "pump-bench" and r["reviewed"] <= window["start"]
            ),
            None,
        ),
        comparisons=savings,
    )


def sign(data, key):
    if (
        not isinstance(key, Ed25519PrivateKey)
        or key.public_key().public_bytes_raw().hex() != data["evaluator"]["public"]
    ):
        raise ValueError("Wrong evaluator")
    if data["schema"] != "nt.water.review.v1" or not data["window"]["ready"]:
        raise ValueError("Wrong packet")
    opinion = dict(digest=sha(data), issued=int(time.time()))
    return dict(**opinion, signature=key.sign(dump(opinion).encode()).hex())


def check(data, opinion):
    issued = whole(opinion["issued"], data["window"]["end"], int(time.time()))
    if opinion["digest"] != sha(data):
        raise ValueError("Evidence changed")
    key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(data["evaluator"]["public"]))
    try:
        key.verify(
            bytes.fromhex(opinion["signature"]),
            dump(dict(digest=sha(data), issued=issued)).encode(),
        )
    except InvalidSignature as e:
        raise ValueError("Signature mismatch") from e
    return dict(
        organisation=data["evaluator"]["organisation"], issued=issued, digest=sha(data)
    )


def handle(s, op, p):
    if op == "enroll_evaluator":
        return enroll(s, p)
    data = packet(s, code(p["asset"]))
    if op == "review_packet":
        return data
    ids = data["asset"], data["pilot"]
    if op == "review_status":
        return check(
            data, s.one("SELECT * FROM opinions WHERE asset=? AND pilot=?", ids)
        )
    result = check(data, p["opinion"])
    s.sql(
        "INSERT INTO opinions VALUES(?,?,?,?,?)",
        (*ids, result["digest"], p["opinion"]["signature"], result["issued"]),
    )
    return result
