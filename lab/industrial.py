"""Experiment entry points for the desktop, DAQ and read-only gateway."""

import asyncio
import json
from pathlib import Path

from .assistant import retrieve, summarize
from .data import SCENARIOS, parse, simulate
from .hydraulics import evaluate_uci
from .life import evaluate
from .qualification import campaign, diagnostics, score_recordings
from .rotating import PROFILES, analyze, burst, pump, read_burst


def add_commands(subs):
    from .fleet.cli import add

    add(subs)
    from . import bench, line, plant_review
    from .neuro import cli as neuro
    from .pilot import cli as pilot
    from .water import cli as water
    from .works import cli as works

    water.add(subs)

    works.add(subs)

    pilot.add(subs)
    neuro.add(subs)
    line.add(subs)
    plant_review.add(subs)

    bench.add(subs)
    p = subs.add_parser("bearings")
    p.add_argument("archive", type=Path)
    p.set_defaults(handler=run)
    p = subs.add_parser("llm-check")
    p.add_argument("--ollama", required=True)
    p.set_defaults(handler=run)
    for cmd in (
        "track",
        "campaign",
        "audit",
        "ask",
        "pump",
        "spectrum",
        "life",
        "hydraulics",
        "field",
        "bridge",
        "endurance",
        "decode",
    ):
        p = subs.add_parser(cmd)
        p.set_defaults(handler=run)
        if cmd == "campaign":
            p.add_argument("--trials", type=int, default=12)
            p.add_argument(
                "--out", type=Path, default=Path("build/native-campaign.csv")
            )
        if cmd in ("track", "audit", "ask", "bridge"):
            g = p.add_mutually_exclusive_group()
            g.add_argument("--csv", type=Path)
            g.add_argument("--case", choices=SCENARIOS, default="drag")
        if cmd == "track":
            p.add_argument("--filter", choices=("ekf", "ukf"), default="ekf")
            p.add_argument("--out", type=Path, default=Path("build/states.csv"))
        if cmd == "ask":
            p.add_argument("query")
            p.add_argument("--ollama", help="Name of an already installed local model")
        if cmd == "bridge":
            g.add_argument("--device")
            for key, port in [
                ("port", 8100),
                ("opc", 4840),
                ("modbus", 1502),
                ("mqtt", None),
            ]:
                p.add_argument("--" + key, type=int, default=port)
            p.add_argument("--influx", action="store_true")
        if cmd == "spectrum":
            p.add_argument("csv", type=Path)
            p.add_argument("--mains", type=int, choices=(50, 60), default=50)
            p.add_argument("--poles", type=int, default=4)
        if cmd == "pump":
            p.add_argument("profile", choices=PROFILES)
            p.add_argument("--burst", type=Path)
        if cmd == "life":
            p.add_argument("--audit", action="store_true")
            p.add_argument("--train", type=Path)
            p.add_argument("--live", type=Path)
        if cmd == "hydraulics":
            p.add_argument("--archive", type=Path, default=Path("build/uci.zip"))
            p.add_argument("--download", action="store_true")
        if cmd == "field":
            p.add_argument("manifest", type=Path)
        if cmd == "endurance":
            p.add_argument("--hours", type=float, default=1.0)
        if cmd == "decode":
            p.add_argument("capture", type=Path)


def run(a):
    if a.op == "bearings":
        from .bearings import compare, extract

        result = compare(extract(a.archive))
        print(json.dumps(result, allow_nan=False, separators=(",", ":")))
        return
    if a.op == "llm-check":
        from .assistant import benchmark

        result = benchmark(a.ollama)
    if a.op == "campaign":
        result = campaign(a.out, a.trials)
        print(json.dumps(result, indent=2))
        if result["passed"] != result["runs"]:
            raise SystemExit(1)
        return
    if a.op == "bridge":
        from .bridge import bridge

        return asyncio.run(bridge(a))
    if a.op == "decode":
        from .network import decode_file

        result = decode_file(a.capture)
    if a.op == "endurance":
        import subprocess

        from .data import ROOT

        if not 0.001 <= a.hours <= 168:
            raise ValueError("Use 0.001–168 simulated hours")
        subprocess.run(
            [str(ROOT / "build/endurance"), str(int(a.hours * 360000))], check=True
        )
        return
    if a.op == "pump":
        import numpy as np

        wave = burst(a.profile)
        if a.burst:
            a.burst.parent.mkdir(parents=True, exist_ok=True)
            np.savetxt(
                a.burst,
                np.column_stack(list(wave.values())),
                delimiter=",",
                header=",".join(wave),
                comments="",
            )
        result = dict(
            profile=a.profile,
            final={k: float(v[-1]) for k, v in pump(a.profile).items()},
            spectrum=analyze(wave),
        )
        del result["spectrum"]["stft_mg"]
    if a.op == "spectrum":
        result = analyze(read_burst(a.csv), a.mains, a.poles)
    if a.op == "life":
        result = evaluate(a.train, a.live, audit=a.audit)
    if a.op == "hydraulics":
        result = evaluate_uci(a.archive, a.download)
    if a.op == "field":
        result = score_recordings(a.manifest)
    if a.op == "track":
        import numpy as np

        from .adaptive import track

        d = parse(a.csv.read_text()) if a.csv else simulate(a.case)
        values = track(d, method=a.filter)
        a.out.parent.mkdir(exist_ok=True, parents=True)
        np.savetxt(
            a.out,
            np.column_stack([d["ms"], *values.values()]),
            delimiter=",",
            header="ms," + ",".join(values),
            comments="",
        )
        result = dict(filter=a.filter, samples=len(d["ms"]), output=str(a.out))
    if a.op in ("audit", "ask"):
        from .server import payload

        d = parse(a.csv.read_text()) if a.csv else simulate(a.case)
        if a.op == "audit":
            result = diagnostics(d)
        else:
            result = retrieve(
                a.query, payload(d, "Recording" if a.csv else "Simulation")
            )
            if a.ollama:
                result = summarize(result, a.ollama)
    print(json.dumps(result, allow_nan=False, indent=2))
