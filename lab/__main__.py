import argparse
import json
from dataclasses import asdict
from pathlib import Path

from .data import ROOT, SCENARIOS, parse, reasons, restore, simulate, store, write_csv
from .health import TRAIN, fit, predict, report
from .industrial import add_commands
from .serialio import capture, run_hil, verify
from .server import serve
from .twin import Motor, calibrate, observe, windows


def main():
    p = argparse.ArgumentParser(prog="python -m lab")
    subs = p.add_subparsers(dest="op", required=True)
    subs.add_parser("train")
    sub = subs.add_parser("evaluate")
    sub.add_argument("--out", type=Path, default=ROOT / "reports")
    sub = subs.add_parser("calibrate")
    sub.add_argument("csv", type=Path)
    sub.add_argument("--out", type=Path, default=Path("build/motor.json"))
    sub = subs.add_parser("hil")
    for name in ["plant", "controller", "gateway"]:
        sub.add_argument("--" + name, required=True)
    sub.add_argument("--trials", type=int, default=1)
    sub.add_argument("--cases", nargs="+", choices=SCENARIOS, default=list(SCENARIOS))
    sub.add_argument("--out", type=Path, required=True)
    for op in ["run", "serve", "capture"]:
        sub = subs.add_parser(op)
        sub.add_argument("--motor", type=Path)
        sub.add_argument("--db", type=Path, default=Path("runs/lab.sqlite"))
        if op != "serve":
            sub.add_argument("--out", type=Path, default=Path("runs/samples.csv"))
            sub.add_argument("--seconds", type=int, default=24)
        if op == "run":
            sub.add_argument("case", nargs="?", choices=SCENARIOS, default="healthy")
            sub.add_argument("--seed", type=int, default=42)
            sub.add_argument("--rpm", type=int, default=1800)
        if op == "capture":
            sub.add_argument("--device", required=True)
        if op == "serve":
            sub.add_argument("--port", type=int, default=8765)
        if op != "capture":
            group = sub.add_mutually_exclusive_group()
            group.add_argument("--csv", type=Path)
            group.add_argument("--session", type=int)
            if op == "serve":
                group.add_argument("--device")
    add_commands(subs)
    a = p.parse_args()
    if hasattr(a, "handler"):
        return a.handler(a)
    if a.op == "train":
        fit()
        print(
            f"Fitted two classifiers and one outlier detector with {len(TRAIN)} synthetic machines. Models rebuild in memory on launch."
        )
        return
    if a.op == "evaluate":
        print(json.dumps(report(a.out), indent=2))
        return
    if a.op == "calibrate":
        params = calibrate(parse(a.csv.read_text()))
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text(json.dumps(asdict(params), indent=2) + "\n")
        print(params)
        return
    if a.op == "hil":
        result = run_hil(a.plant, a.controller, a.gateway, a.cases, a.out, a.trials)
        print(json.dumps(result, indent=2))
        if not all(all(r["checks"].values()) for r in result.values()):
            raise SystemExit(1)
        return
    motor = Motor(**json.loads(a.motor.read_text())) if a.motor else Motor()
    d = None
    if getattr(a, "csv", None):
        d = parse(a.csv.read_text())
    if getattr(a, "session", None) is not None:
        d = restore(a.db, a.session)
    if a.op == "serve":
        serve(a.port, d, a.device, motor)
        return
    source = "replay"
    if a.op == "capture":
        if not 1 <= a.seconds <= 3600:
            p.error("Capture duration must be 1–3600 seconds")
        d = capture(a.device, a.seconds)
        source = "gateway"
    elif d is None:
        d = simulate(a.case, a.seed, a.seconds, a.rpm)
        source = f"sim/{a.case}/{a.seed}/{a.rpm}"
    a.db.parent.mkdir(parents=True, exist_ok=True)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    if a.out.resolve() == a.db.resolve():
        p.error("CSV output must differ from database")
    key = store(d, source, a.db)
    write_csv(d, a.out)
    end, x = windows(d, observe(d, motor))
    last = (
        predict(x[-1:])
        if len(x) and end[-1] >= len(d["ms"]) - 51 and d["state"][-1] == 1
        else []
    )
    result = {
        "source": source,
        "session": key,
        "samples": len(d["ms"]),
        "faults": reasons(d["faults"][-1]),
        "latest_advisory": last or None,
    }
    if source.startswith("sim") and a.rpm == 1800 and a.seconds >= 20:
        result["checks"] = verify(d, a.case)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, RuntimeError, OSError) as e:
        raise SystemExit(str(e))
