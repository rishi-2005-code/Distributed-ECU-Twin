"""Trusted local host tools. Browser users cannot provision devices or send external data."""

import getpass
import json
import os
import sqlite3
import ssl
from datetime import datetime
from pathlib import Path

from ..bench import audit
from ..data import parse
from . import edge, security
from .analysis import waveform
from .store import Store


def add(subs):
    p = subs.add_parser(
        "fleet", help="Asset management, maintenance and device services"
    )
    p.set_defaults(handler=run)
    p.add_argument("--db", type=Path, default=Path("runs/fleet.sqlite"))
    cmd = p.add_subparsers(dest="task", required=True)
    for name in ("demo", "serve", "collector"):
        q = cmd.add_parser(name)
        q.add_argument(
            "--port", type=int, default=8843 if name == "collector" else 8780
        )
        if name == "serve":
            q.add_argument("--reports", type=Path)
        if name == "demo":
            q.add_argument("--size", default=18, type=int)
        if name == "collector":
            q.add_argument("--listen", default="127.0.0.1")
            for k in ("cert", "key"):
                q.add_argument("--" + k, required=True)
    q = cmd.add_parser(
        "sense", help="Inspect an image, temperature grid, WAV or electrical burst"
    )
    q.add_argument("kind", choices=["current", "visual", "sound", "thermal"])
    q.add_argument("path", type=Path)
    q.add_argument("--reference", type=Path)
    q.add_argument("--asset")
    q.add_argument("--end", type=int)
    q.add_argument("--mains", type=int, default=50)
    q.add_argument("--poles", type=int, default=4)
    q.add_argument("--record", action="store_true")
    q.add_argument("--device")
    q = cmd.add_parser("benchmark")
    q.add_argument("--csv", type=Path)
    q.add_argument("--epochs", type=int, default=55)
    q = cmd.add_parser("rtu")
    q.add_argument("asset")
    q.add_argument("port")
    q.add_argument("--unit", required=True, type=int)
    q = cmd.add_parser("peer")
    q.add_argument("site")
    q.add_argument("--revoke", action="store_true")
    q = cmd.add_parser("publish")
    q.add_argument("site")
    q.add_argument("url")
    q.add_argument("--ca")
    q.add_argument(
        "--secret-file",
        type=Path,
        help="Read the site-specific key from a protected credential file",
    )
    q = cmd.add_parser("report")
    q.add_argument("out", type=Path)
    q.add_argument("--site", default="")
    q = cmd.add_parser("user")
    q.add_argument("user")
    q.add_argument("role", choices=[*security.ACCESS, "admin"])
    q = cmd.add_parser("revoke")
    q.add_argument("user")
    for name in ("backup", "restore"):
        cmd.add_parser(name).add_argument("archive", type=Path)
    q = cmd.add_parser("apply")
    q.add_argument("file", type=Path, help="JSON list of local operations")
    q = cmd.add_parser("import")
    q.add_argument("kind", choices=["bench", "waveform", "gateway", "power"])
    q.add_argument("path", type=Path)
    q.add_argument("--asset")
    q.add_argument("--end", type=int)
    q.add_argument("--temp-c", type=float)
    q.add_argument("--kw", type=float)
    q.add_argument("--rpm", type=float)
    q.add_argument("--vibration-mg", type=float)
    q.add_argument("--mains", type=float, default=50)
    q = cmd.add_parser("meter")
    q.add_argument("path", type=Path)
    q.add_argument("--mains", type=float, default=50)
    q = cmd.add_parser("dispatch")
    q.add_argument("id", type=int)
    q.add_argument("config", type=Path)
    q.add_argument("--send", action="store_true")
    q = cmd.add_parser("provision")
    q.add_argument("device")
    q.add_argument("port")
    q.add_argument("url")
    q.add_argument("ca", type=Path)
    for name in ("pair", "authorize", "stage", "spool", "forward"):
        q = cmd.add_parser(name)
        q.add_argument("device")
        if name in ("pair", "authorize"):
            q.add_argument("version", type=int)
        if name == "pair":
            q.add_argument("asset")
            q.add_argument("--rotate", action="store_true")
        if name == "stage":
            for k in ("image", "inventory", "public_key", "bundle"):
                q.add_argument(k, type=Path)
        if name in ("spool", "forward"):
            q.add_argument("--queue", type=Path, default=Path("runs/queue.sqlite"))
            if name == "spool":
                q.add_argument("file", type=Path)
            else:
                q.add_argument("url")
                q.add_argument("--ca")


def get(name):
    return os.getenv(name) or getpass.getpass(name + " (hidden) ")


def load_record(a, s):
    import numpy as np

    key, t = a.asset, a.end
    if a.kind == "bench":
        doc = audit(a.path)
        cfg = doc["meta"]
        if cfg["origin"] != "serial":
            raise ValueError("Synthetic recordings belong in demo mode")
        key = cfg["asset"]
        t = int(
            datetime.fromisoformat(cfg["captured_utc"]).timestamp() + cfg["seconds"]
        )
        r = doc["metrics"]
        x = dict(
            temp_c=r["temp_c"],
            rpm=r["median_rpm"],
            vibration_mg=r["vibration_mg"],
            amps=max(0, r["bus_a"]),
            kw=max(0, r["mean_power_w"] / 1000),
            seconds=cfg["seconds"],
        )
        if cfg["hours"] is not None:
            x.update(hours=cfg["hours"])
        uid = doc["raw_sha256"]
    else:
        import hashlib

        uid = hashlib.sha256(a.path.read_bytes()).hexdigest()
        if a.kind == "power":
            from .power import meter

            x = meter(a.path, a.mains)
            x.update(temp_c=a.temp_c, rpm=a.rpm, vibration_mg=a.vibration_mg)
        elif a.kind == "waveform":
            x = waveform(a.path, a.mains)
            x.update(temp_c=a.temp_c, kw=a.kw)
        else:
            g = parse(a.path.read_text())
            if len(g["ms"]) < 10:
                raise ValueError("Insufficient samples")
            x = dict(
                seconds=float(np.ptp(g["ms"]) / 1000),
                temp_c=float(g["temp_c"].mean()),
                rpm=float(g["rpm"].mean()),
                amps=max(0.0, float(g["bus_a"].mean())),
                kw=max(0.0, float((g["bus_v"] * g["bus_a"]).mean() / 1000)),
                vibration_mg=float(g["accel_mg"].std()),
                flags=int(
                    not g["valid"].all()
                    or (np.diff(g["seq"]) % 256 != 1).any()
                    or g["faults"].any()
                ),
            )
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        result = s.add(key, t, x, "import:" + a.kind, uid)
        s.log("host", "import", key, uid)
        return result


def execute(a):
    from .demo import demo
    from .http import server

    task = a.task
    if task == "sense" and not a.record:
        from .evidence import operate

        return operate(a, None)
    if task == "benchmark":
        try:
            from research.lifetime import run as compare
        except ImportError as e:
            raise ValueError(
                "Install requirements-research.txt in your research environment"
            ) from e
        return compare(a.csv, a.epochs)
    if task == "meter":
        from .power import meter

        return meter(a.path, a.mains)
    if task == "restore":
        return security.restore(a.archive, a.db, get("FLEET_BACKUP_PASSWORD"))
    if task in ("spool", "forward"):
        a.queue.parent.mkdir(exist_ok=True, parents=True)
        q = edge.Spool(a.queue)
        try:
            if task == "spool":
                for p in json.loads(a.file.read_text()):
                    q.put(a.device, p["t"], p["version"], p["reading"])
                return dict(
                    queued=q.db.execute("SELECT COUNT(*) FROM spool").fetchone()[0]
                )
            return q.send(
                a.device,
                get("DEVICE_SECRET"),
                a.url,
                ssl.create_default_context(cafile=a.ca),
            )
        finally:
            q.db.close()
    s = demo(a.size) if task == "demo" else Store(a.db)
    try:
        if task in ("demo", "serve", "collector"):
            if (
                task == "serve"
                and not s.sql("SELECT COUNT(*) FROM users").fetchone()[0]
            ):
                raise ValueError("Enroll a local user with fleet user first")
            args = [a.listen, a.cert, a.key] if task == "collector" else []
            with server(s, a.port, *args) as http:
                print(
                    f"TLS collector on {a.listen}:{a.port}"
                    if args
                    else f"Fleet ready at http://127.0.0.1:{a.port}/fleet/",
                    flush=True,
                )
                http.reports = getattr(a, "reports", None)
                http.serve_forever()
        if task == "report":
            from .report import write

            return write(s, a.out, a.site)
        if task in ("peer", "publish"):
            from .network import enroll, publish

            if task == "peer":
                return enroll(s, a.site, a.revoke)
            if a.secret_file:
                key = a.secret_file.read_text(encoding="ascii").strip()
                if len(key) != 64 or any(c not in "0123456789abcdef" for c in key):
                    raise ValueError("Invalid peer key file")
            else:
                key = get("FLEET_SITE_SECRET")
            return publish(s, a.site, a.url, key, a.ca)
        if task == "rtu":
            from .rtu import poll

            return poll(s, a.asset, a.port, a.unit)
        if task == "user":
            return dict(
                totp_seed=security.enroll(s, a.user, a.role, get("FLEET_PASSWORD"))
            )
        if task == "revoke":
            with s.db:
                s.sql("DELETE FROM users WHERE name=?", (a.user,))
                s.sql("DELETE FROM sessions WHERE name=?", (a.user,))
                s.log("host", "revoke", detail=a.user)
            return {"revoked": a.user}
        if task == "backup":
            return security.backup(s, a.archive, get("FLEET_BACKUP_PASSWORD"))
        if task == "apply":
            return [
                s.call(row["op"], row.get("params", {}), "host")
                for row in json.loads(a.file.read_text())
            ]
        if task == "sense":
            from .evidence import operate

            return operate(a, s)
        if task == "import":
            return load_record(a, s)
        if task == "provision":
            from time import monotonic
            from urllib.parse import urlsplit

            import serial

            target = urlsplit(a.url)
            if (
                target.scheme != "https"
                or not target.hostname
                or target.username
                or target.path != "/edge"
            ):
                raise ValueError("Use https://hostname:port/edge")
            row = s.one(
                "SELECT secret,version FROM devices WHERE id=? AND enabled=1",
                (a.device,),
            )
            cert = a.ca.read_text().replace("\n", "|")
            fields = [
                "SETUP1",
                a.device,
                row["secret"],
                get("DEVICE_SSID"),
                get("DEVICE_WIFI_PASSWORD"),
                a.url,
                cert,
                str(row["version"]),
            ]
            if any("\n" in v or "\r" in v for v in fields) or not cert.startswith(
                "-----BEGIN CERTIFICATE-----"
            ):
                raise ValueError("Invalid provisioning fields")
            with serial.Serial(a.port, 230400, timeout=0.5, write_timeout=5) as port:
                deadline = monotonic() + 12
                while monotonic() < deadline:
                    if port.readline(192).strip() == b"ID fleet-setup-v1":
                        port.write(("\n".join(fields) + "\n").encode())
                        break
                else:
                    raise ValueError("No unprovisioned wireless recorder found")
                deadline = monotonic() + 10
                while monotonic() < deadline:
                    if port.readline(192).strip() == b"PAIRED":
                        return {"paired": a.device}
                raise ValueError("No pairing confirmation")
        if task == "pair":
            return dict(secret=edge.pair(s, a.device, a.asset, a.version, a.rotate))
        if task == "stage":
            return edge.stage(s, a.device, a.image, a.inventory, a.public_key, a.bundle)
        if task == "authorize":
            edge.authorize(s, a.device, a.version)
            return {"authorized": a.version}
        if task == "dispatch":
            from .services import dispatch_order

            r = s.one("SELECT * FROM outgoing WHERE id=?", (a.id,))
            cfg = json.loads(a.config.read_text())[r["provider"]]
            fields = {
                **cfg.get("fields", {}),
                **cfg.get("assets", {}).get(json.loads(r["payload"])["asset"], {}),
            }
            if not a.send:
                return dict(
                    preview=True,
                    provider=r["provider"],
                    payload={**json.loads(r["payload"])["payload"], **fields},
                )
            return dispatch_order(
                s,
                a.id,
                cfg["url"],
                {cfg.get("header", "Authorization"): get("ERP_AUTH")},
                fields,
                "host",
            )
    finally:
        s.db.close()


def run(a):
    try:
        print(json.dumps(execute(a), allow_nan=False, indent=2))
    except KeyboardInterrupt:
        return
    except (sqlite3.Error, TypeError, KeyError) as exc:
        raise ValueError(
            "Check the request format, identities and previous imports"
        ) from exc
