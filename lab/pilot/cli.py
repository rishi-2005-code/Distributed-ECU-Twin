"""Engineering host commands. No device polling or order transmission on startup."""

import asyncio
import json
import sqlite3
from pathlib import Path

from ..fleet.store import Store
from . import acceptance, gateway, orders, sensing, tenants


def add(subs):
    p = subs.add_parser(
        "pilot", help="Industrial validation, acquisition and deployment"
    )
    p.set_defaults(handler=run)
    p.add_argument("--db", type=Path, default=Path("runs/fleet.sqlite"))
    commands = p.add_subparsers(dest="task", required=True)
    q = commands.add_parser("qualify")
    q.add_argument("folders", nargs="+", type=Path)
    for key in ("receipt", "reference", "instrument"):
        q.add_argument("--" + key, type=Path, required=True)
    q = commands.add_parser("vibration")
    q.add_argument("path", type=Path)
    q.add_argument("--reference", type=Path, required=True)
    q.add_argument(
        "--scale", type=float, required=True, help="Calibrated mg per ADC count"
    )
    q.add_argument("--threshold-db", type=float, default=6)
    q.add_argument("--asset")
    q.add_argument("--end", type=int)
    q = commands.add_parser("capture")
    q.add_argument("out", type=Path)
    q.add_argument("--device", required=True, type=int)
    q.add_argument("--rate", type=int, default=48000)
    q.add_argument("--seconds", type=int, default=10)
    q = commands.add_parser("life")
    q.add_argument("path", type=Path)
    q.add_argument("--coverage", type=float, default=0.9)
    q = commands.add_parser("gateway")
    q.add_argument("config", type=Path)
    q.add_argument("--queue", type=Path, required=True)
    g = q.add_mutually_exclusive_group(required=True)
    g.add_argument("--snapshot", type=Path)
    g.add_argument("--opc", action="store_true")
    q = commands.add_parser("erp")
    q.add_argument("config", type=Path)
    q.add_argument("item", type=int)
    g = q.add_mutually_exclusive_group(required=True)
    g.add_argument("--send", action="store_true")
    g.add_argument("--status", action="store_true")
    for task in ("dossier", "tenants"):
        q = commands.add_parser(task)
        if task == "dossier":
            q.add_argument("--asset", required=True)
        else:
            q.add_argument("config", type=Path)
        q.add_argument("--out", type=Path, required=True)


def execute(a):
    def cfg(path):
        return json.loads(path.read_text())

    if a.task == "capture":
        sensing.acquire(a.out, a.device, a.rate, a.seconds)
        return dict(path=str(a.out), sha256=acceptance.digest(a.out))
    if a.task == "gateway":
        tags = cfg(a.config)
        return gateway.queue(
            tags,
            asyncio.run(gateway.sample(tags)) if a.opc else cfg(a.snapshot),
            a.queue,
        )
    if a.task == "tenants":
        return tenants.render(cfg(a.config), a.out)
    if a.task == "life":
        return sensing.calibrate(a.path, a.coverage)
    if a.task == "vibration":
        comparison = sensing.vibration(a.path, a.reference, a.scale, a.threshold_db)
        if a.asset is None and a.end is None:
            return comparison
        if not a.asset or not a.end:
            raise ValueError("Supply both asset and end time to record")
    if not a.db.is_file():
        raise ValueError("Select a provisioned site database with --db")
    s = Store(a.db)
    try:
        if a.task == "erp":
            return orders.exchange(s, cfg(a.config), a.item, a.send)
        if a.task == "qualify":
            return acceptance.qualify(
                s, a.folders, a.receipt, a.reference, a.instrument
            )
        if a.task == "dossier":
            return acceptance.dossier(s, a.asset, a.out)
        if a.task == "vibration":
            from ..fleet.evidence import record

            return record(
                s,
                a.asset,
                a.end,
                "vibration",
                comparison,
                comparison["sha256"],
                comparison["reference"],
            )
        raise ValueError("Unknown host action")
    finally:
        s.db.close()


def run(a):
    try:
        print(json.dumps(execute(a), allow_nan=False, indent=2))
    except (
        KeyError,
        TypeError,
        AttributeError,
        sqlite3.IntegrityError,
        ImportError,
    ) as e:
        raise ValueError(
            "Check adapter dependencies, input, credentials and duplicate records"
        ) from e
