"""Host studies. The serial HIL and spool are explicit opt-ins."""

import json
from pathlib import Path

from . import edge, examples, report


def add(subs):
    p = subs.add_parser(
        "works", help="Engineering studies, offline capture and isolated HIL"
    )
    choices = p.add_subparsers(dest="task", required=True)
    p.set_defaults(handler=run)
    choices.add_parser("example")
    q = choices.add_parser("analyze")
    q.add_argument("input", type=Path)
    q = choices.add_parser("queue")
    q.add_argument("input", type=Path)
    q.add_argument("--config", type=Path, required=True)
    q.add_argument("--spool", type=Path, required=True)
    q = choices.add_parser("hil")
    q.add_argument("--device", help="Explicit isolated UART HIL board only")


def read(path):
    if path.stat().st_size > 32_000_000:
        raise ValueError("Oversized study")
    return json.loads(path.read_text())


def run(a):
    if a.task == "example":
        result = examples.packet()
    elif a.task == "analyze":
        result = report.analyze(read(a.input))
    elif a.task == "hil":
        result = edge.bench(a.device)
    else:
        from ..pilot.gateway import queue

        raw = read(a.input)
        config = read(a.config)
        try:
            if raw["origin"] != "import":
                raise ValueError("Synthetic data cannot enter the site spool")
            # Keep offsets, scaling and identities under operator control.
            frames = raw["frames"]
            profile = config["image"]
            if len(frames) != len(profile["frames"]):
                raise ValueError("Wrong image count")
            joined = []
            for frame, mapping in zip(frames, profile["frames"], strict=True):
                if set(frame) != {
                    "local_ns",
                    "offset_ns",
                    "good",
                    "locked",
                    "master",
                    "hex",
                }:
                    raise ValueError("Expected raw bytes and clock metadata")
                joined.append({**mapping, **frame})
            snapshot = edge.decode(dict(profile, frames=joined))
            result = queue(config, snapshot["values"], a.spool)
        except (KeyError, TypeError, IndexError) as err:
            raise ValueError("Check mapping and image fields") from err
    print(json.dumps(result, indent=2, allow_nan=False))
    if a.task == "hil" and not result["passed"]:
        raise SystemExit(1)
