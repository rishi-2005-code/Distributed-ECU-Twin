"""Site operator identities and authenticated snapshots. Host OS protects live state."""

import hashlib
import hmac
import os
import secrets
import sqlite3
import time
from pathlib import Path

import pyotp
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .store import ACCESS, Store, code


def derive(password, salt):
    if not isinstance(password, str) or not 14 <= len(password) <= 512:
        raise ValueError("Use a unique passphrase of 14–512 characters")
    return hashlib.scrypt(
        password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=64 * 1024**2, dklen=32
    )


def enroll(s, user, role, password):
    code(user)
    if role not in {*ACCESS, "admin"} or s.demo:
        raise ValueError("Select a site role")
    seed = pyotp.random_base32()
    salt = os.urandom(16)
    digest = derive(password, salt)
    with s.lock, s.db:
        s.sql(
            "INSERT INTO users VALUES(?,?,?,?,?,?)",
            (user, role, salt.hex(), digest.hex(), seed, -1),
        )
        s.log("host", "enroll", detail=[user, role])
    return seed


def token_key(token):
    return hashlib.sha256(token.encode()).hexdigest()


def login(s, user, password, otp):
    now = int(time.time())
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        # Global throttle includes unknown accounts. Local operator endpoint only.
        if (
            s.sql(
                "SELECT count(*) FROM journal WHERE action='denied' AND t>?",
                (now - 60,),
            ).fetchone()[0]
            >= 10
        ):
            raise PermissionError("Too many attempts")
        row = s.one("SELECT * FROM users WHERE name=?", (code(user),), False)
        valid = False
        try:
            k = derive(password, bytes.fromhex(row["salt"]) if row else bytes(16))
            valid = (
                row
                and hmac.compare_digest(k.hex(), row["verifier"])
                and row["last"] < now // 30
                and isinstance(otp, str)
                and otp.isdigit()
                and len(otp) == 6
                and pyotp.TOTP(row["seed"]).verify(otp, for_time=now)
            )
        except ValueError:
            pass
        if valid:
            token = secrets.token_urlsafe(32)
            s.sql("DELETE FROM sessions WHERE until<=?", (now,))
            s.sql("UPDATE users SET last=? WHERE name=?", (now // 30, user))
            s.sql(
                "INSERT INTO sessions VALUES(?,?,?)",
                (token_key(token), user, now + 1800),
            )
            s.log(user, "login")
            return dict(token=token, role=row["role"], user=user)
        s.log(user, "denied")
    raise PermissionError("Check credentials or wait for a fresh code")


def identify(s, token):
    if s.demo:
        return "demo", "admin"
    with s.lock:
        r = s.one(
            "SELECT u.name,u.role FROM users u JOIN sessions t ON t.name=u.name WHERE t.token=? AND t.until>?",
            (token_key(token), time.time()),
            False,
        )
    if not r:
        raise PermissionError("Sign in again")
    return r["name"], r["role"]


def logout(s, token):
    with s.lock, s.db:
        s.sql("DELETE FROM sessions WHERE token=?", (token_key(token),))


def backup(s, dest, password):
    salt, nonce = os.urandom(16), os.urandom(12)
    with s.lock:
        s.audit()
        raw = s.db.serialize()
    blob = AESGCM(derive(password, salt)).encrypt(nonce, raw, b"ECUT1")
    with open(os.open(dest, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as f:
        f.write(b"ECUT1" + salt + nonce + blob)
    return {"bytes": len(blob)}


def restore(source, dest, password):
    data = Path(source).read_bytes()
    if data[:5] != b"ECUT1":
        raise ValueError("Unknown archive format")
    try:
        raw = AESGCM(derive(password, data[5:21])).decrypt(
            data[21:33], data[33:], data[:5]
        )
    except InvalidTag as e:
        raise ValueError("Incorrect passphrase or damaged file") from e
    src = Store()
    try:
        src.db.deserialize(raw)
        if src.sql("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Invalid snapshot")
        src.audit()
        with src.db:
            from ..pilot.tenants import bind
            from .field import reset_installation

            bind(src)

            src.sql("DELETE FROM sessions")
            src.sql("DELETE FROM peers")
            reset_installation(src)
            src.sql("UPDATE devices SET enabled=0")
            src.sql("UPDATE releases SET state='Suspended'")
            src.sql("UPDATE outgoing SET state='Unconfirmed' WHERE state='Queued'")
            src.log("host", "restore")
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).touch(mode=0o600, exist_ok=False)
        db = sqlite3.connect(dest)
        try:
            src.db.backup(db)
        finally:
            db.close()
    finally:
        src.db.close()
    return {
        "restored": str(dest),
        "requires": "Re-pair devices and reconcile unsent orders",
    }
