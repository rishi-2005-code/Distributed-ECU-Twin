"""Capture, replay, study and exchange evidence without connecting to a controller."""

import json
from pathlib import Path

from ..works.cli import read
from . import bench, model, twin


def add(subs):
    root = subs.add_parser("water", help="Pump bench, drive-only inference and twin")
    root.set_defaults(handler=run)
    sub = root.add_subparsers(dest="task", required=True)
    sub.add_parser("example")
    q = sub.add_parser("cycles")
    q.add_argument("archive", type=Path)
    q.add_argument("--watts", type=Path)
    q = sub.add_parser("attest")
    q.add_argument("packet", type=Path)
    q.add_argument("--private", type=Path, required=True)
    capture = sub.add_parser("capture")
    capture.add_argument("--device", required=True)
    capture.add_argument("--frames", type=int, required=True)
    capture.add_argument("--out", type=Path, required=True)
    for name in ("qualify", "from-bench", "submit"):
        q = sub.add_parser(name)
        q.add_argument("raw", type=Path)
        q.add_argument("profile", type=Path)
        if name == "submit":
            q.add_argument("--db", required=True, type=Path)
            q.add_argument("--asset", required=True)
        if name == "from-bench":
            q.add_argument("parameters", type=Path)
            q.add_argument("--window", type=int, required=True)
    q = sub.add_parser("estimate")
    q.add_argument("calibration", type=Path)
    q.add_argument("rpm", type=float)
    q.add_argument("kw", type=float)
    sub.add_parser("study").add_argument("input", type=Path)


def run(a):
    if a.task == "cycles":
        from . import cycles

        result = (
            cycles.predict(a.archive, read(a.watts))
            if a.watts
            else cycles.evaluate(a.archive)
        )
    elif a.task == "attest":
        from cryptography.hazmat.primitives.serialization import load_pem_private_key

        from .witness import sign

        result = sign(
            read(a.packet), load_pem_private_key(a.private.read_bytes(), password=None)
        )
    elif a.task == "capture":
        bench.acquire(a.device, a.out, a.frames)
        result = dict(path=str(a.out), frames=a.frames, review="Pending")
    elif a.task == "example":
        result = dict(origin="synthetic", pump_twin=twin.packet())
    elif a.task == "study":
        result = model.study(read(a.input)["pump_twin"])
    elif a.task == "estimate":
        result = model.inverse(read(a.calibration), a.rpm, a.kw)
    else:
        if a.raw.stat().st_size > 4_032_000:
            raise ValueError("Oversized capture")
        profile = read(a.profile)
        raw = a.raw.read_bytes()
        if a.task == "submit":
            from ..fleet.store import Store

            if not a.db.is_file():
                raise ValueError("Select an existing site database")
            store = Store(a.db)
            try:
                result = bench.submit(store, a.asset, raw, profile)
            finally:
                store.db.close()
        elif a.task == "qualify":
            result = bench.qualify(raw, profile)
        elif a.task == "from-bench":
            result = bench.site_capture(raw, profile)
            if not 0 < a.window < len(result["windows"]):
                raise ValueError("Require qualified running window")
            params = read(a.parameters)
            if params["origin"] != "import":
                raise ValueError("Use your site's calibration and operating reference")
            x = params["pump_twin"]
            x.update(
                measurement=result["windows"][a.window]["mean"],
                bench=dict(sha256=result["sha256"], window=a.window),
            )
            model.study(x)
            result = params
    print(json.dumps(result, indent=2, allow_nan=False))
