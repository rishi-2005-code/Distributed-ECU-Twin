"""Two pump and two cutter line. All decisions stay inside simulation or serial HIL."""

import csv
import hashlib
import json
import subprocess
import time
from contextlib import ExitStack
from pathlib import Path

from .data import ROOT
from .fleet.analysis import number

FAULTS = (
    "Pump A out",
    "Pump B out",
    "Cutter A out",
    "Cutter B out",
    "Screen conveyor jam",
    "Inlet surge",
    "Level disagreement",
    "Level ECU offline",
    "Shared supply loss",
    "Pump derating",
    "Cutter restriction",
    "Quality loss",
)
POLICIES = (
    "Fixed rotation",
    "Shift pumping off peak",
    "Shift pumps and cutters off peak",
)
COLUMNS = (
    "minute",
    "levels",
    "buffer_pct",
    "screen_pct",
    "disabled",
    "previous",
    "peak",
    "policy",
)
BINARY = ROOT / "build" / "line"


def oee(planned, run, ideal_rate, total, good):
    number(planned, 0.001)
    number(run, 0, planned)
    number(ideal_rate, 0.001)
    number(total)
    number(good, 0, total)
    if total > ideal_rate * run / 60 + 1e-6:
        raise ValueError("Output exceeds the specified ideal running rate")
    return dict(
        availability=run / planned,
        performance=total * 60 / (ideal_rate * run) if run else None,
        quality=good / total if total else None,
        oee=good * 60 / (ideal_rate * planned),
    )


def rows(mask=0, start=480, duration=300, inflow=9.4, policy=0, seed=0):
    for value, low, high in [
        (mask, 0, 4095),
        (start, 0, 1439),
        (duration, 1, 1440),
        (policy, 0, 2),
        (seed, 0, 5000),
    ]:
        if type(value) is not int or not low <= value <= high:
            raise ValueError("Invalid plant test settings")
    number(inflow, 0.1, 35)
    if not BINARY.is_file():
        raise ValueError("Run make build/line first")
    cmd = [str(BINARY), *map(str, (mask, start, duration, inflow, policy, seed))]
    out = subprocess.check_output(cmd, text=True, timeout=8)
    return [
        {k: float(x) for k, x in row.items()}
        for row in csv.DictReader(out.splitlines())
    ]


def summary(data):
    def total(k):
        return sum(r[k] for r in data)

    good = sum(r["out_m3h"] * r["quality"] for r in data) / 60
    produced = total("out_m3h") / 60
    active = sum(r["out_m3h"] > 0 for r in data)
    return dict(
        policy=int(data[0]["policy"]),
        energy_kwh=round(total("kw") / 60, 3),
        cost_inr=round(total("inr"), 2),
        starts=sum((int(r["demand"]) & ~int(r["previous"])).bit_count() for r in data),
        runtime_min=[
            sum(bool(int(r["demand"]) & (1 << i)) for r in data) for i in range(4)
        ],
        available_min=[
            sum(not int(r["disabled"]) & (1 << i) for r in data) for i in range(4)
        ],
        intake_m3=round(total("in_m3h") / 60, 3),
        overflow_m3=round(total("spill_m3"), 3),
        processed_m3=round(produced, 3),
        good_m3=round(good, 3),
        backup_minutes=sum(bool(int(r["events"]) & 2) for r in data),
        **oee(len(data), active, 17, produced, good),
    )


def simulate(mask=16, start=480, duration=300, inflow=9.4, seed=0):
    trials = [rows(mask, start, duration, inflow, i, seed) for i in range(3)]
    options = list(map(summary, trials))
    # The cost comparator may not save money by spilling water or postponing throughput.
    ref = options[0]
    choices = [
        p
        for p in options
        if p["overflow_m3"] <= ref["overflow_m3"] and p["good_m3"] >= ref["good_m3"]
    ]
    winner = min(choices, key=lambda x: (x["cost_inr"], x["starts"]))
    data = trials[winner["policy"]]
    events = []
    counterfactual = rows(0, start, duration, inflow, winner["policy"], seed)
    for label, test in [
        ("Standby in use", lambda r: int(r["events"]) & 2),
        ("Level input rejected", lambda r: int(r["alarm"]) & 1),
        ("Screen backs up", lambda r: int(r["alarm"]) & 16),
        ("Buffer blocks pumps", lambda r: int(r["alarm"]) & 8),
        ("Wet well reaches upper switch", lambda r: r["wet"] >= 18),
        ("Overflow", lambda r: r["spill_m3"] > 0),
        ("Downstream output stops", lambda r: r["out_m3h"] == 0),
    ]:
        first = next(
            (
                int(r["minute"])
                for r, base in zip(data[start:], counterfactual[start:])
                if test(r) and not test(base)
            ),
            None,
        )
        if first is not None:
            events.append(dict(minute=first, label=label))
    return dict(
        source="simulation",
        faults=[v for i, v in enumerate(FAULTS) if mask & (1 << i)],
        mask=mask,
        policy_names=POLICIES,
        start=start,
        duration=duration,
        options=options,
        best=winner,
        delta_inr=round(ref["cost_inr"] - winner["cost_inr"], 2),
        cascade=sorted(events, key=lambda e: e["minute"]),
        frames=[
            [
                int(r["minute"]),
                round(r["wet"], 3),
                round(r["buffer"], 3),
                round(r["screen"], 3),
                int(r["demand"]),
                int(r["levels"]),
                int(r["disabled"]),
                round(r["kw"], 2),
                round(r["out_m3h"], 2),
                int(r["alarm"]),
            ]
            for r in data
        ],
    )


def exchanges(data, width):
    if type(width) is not int or width not in (1, 4):
        raise ValueError("Use one combined board or four addressed boards")
    nodes = [0] if width == 1 else [1, 2, 3, 4]
    for r in data:
        for index, node in enumerate(nodes):
            frame = "Q " + str(node) + " " + " ".join(str(int(r[k])) for k in COLUMNS)
            mask = (1 << (node - 1)) if node else 15
            expected = [
                "R",
                str(node),
                str(int(r["minute"])),
                str(int(r["demand"]) & mask),
                str(int(r["alarm"])),
            ]
            yield index, frame, expected


def transcript(data, width, ports=None):
    """Hash the normalized query and reply stream. A mismatch cannot produce a receipt."""
    digest = hashlib.sha256()
    count = 0
    for index, frame, expected in exchanges(data, width):
        sent = (frame + "\n").encode("ascii")
        resp = expected
        if ports is not None:
            port = ports[index]
            port.write(sent)
            resp = port.readline(100).decode("ascii").split()
            if resp != expected:
                raise ValueError(
                    f"HIL disagreement or timeout at minute {expected[2]}, node {expected[1]}"
                )
        digest.update(sent)
        digest.update((" ".join(resp) + "\n").encode("ascii"))
        count += 1
    return dict(replies=count, sha256=digest.hexdigest())


def compare(data, ports):
    return transcript(data, len(ports), ports)["replies"]


def replay(data, names):
    import serial

    if len(names) not in (1, 4) or len(set(names)) != len(names):
        raise ValueError("Supply one or four distinct ports")
    with ExitStack() as stack:
        ports = [
            stack.enter_context(serial.Serial(n, 230400, timeout=0.5, write_timeout=1))
            for n in names
        ]
        for port in ports:
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                port.write(b"ID\n")
                if port.readline(128).strip() == b"ID process-hil-v1":
                    break
            else:
                raise ValueError("Expected the isolated line_hil firmware")
            time.sleep(0.15)
            port.reset_input_buffer()
        return dict(
            source="serial HIL",
            firmware="process-hil-v1",
            nodes=len(ports),
            **transcript(data, len(ports), ports),
        )


def add(subs):
    p = subs.add_parser("plant", help="Sewage treatment line simulation and dry HIL")
    p.set_defaults(handler=run)
    p.add_argument(
        "--mask",
        type=int,
        default=16,
        help="Bit combination in order: " + ", ".join(FAULTS),
    )
    p.add_argument("--start", type=int, default=480)
    p.add_argument("--duration", type=int, default=300)
    p.add_argument("--inflow", type=float, default=9.4)
    p.add_argument("--trace", type=Path)
    p.add_argument(
        "--receipt", type=Path, help="Save a successful serial replay for plant-review"
    )
    group = p.add_mutually_exclusive_group()
    group.add_argument("--devices", nargs="+")
    group.add_argument("--campaign", action="store_true")


def run(a):
    if a.receipt and not a.devices:
        raise ValueError("Serial replay receipts require --devices")
    if a.campaign:
        print(subprocess.check_output([str(BINARY), "4096"], text=True).strip())
        return
    result = simulate(a.mask, a.start, a.duration, a.inflow)
    result.pop("frames")
    data = rows(a.mask, a.start, a.duration, a.inflow, result["best"]["policy"])
    if a.trace:
        a.trace.parent.mkdir(exist_ok=True, parents=True)
        with a.trace.open("x") as f:
            w = csv.DictWriter(f, fieldnames=data[0])
            w.writeheader()
            w.writerows(data)
    if a.devices:
        receipt = replay(data, a.devices)
        receipt.update(
            completed_utc=int(time.time()),
            scenario=dict(
                mask=a.mask,
                start=a.start,
                duration=a.duration,
                inflow=a.inflow,
                policy=result["best"]["policy"],
            ),
        )
        if a.receipt:
            a.receipt.parent.mkdir(exist_ok=True, parents=True)
            with a.receipt.open("x") as f:
                f.write(json.dumps(receipt, indent=2, allow_nan=False) + "\n")
        result["replay"] = receipt
    print(json.dumps(result, indent=2))
