"""Read-only recording plus an opt-in sequencer for three isolated HIL nodes."""

import json
import time
from contextlib import ExitStack

import numpy as np
import serial

from .data import HEADER, parse, write_csv

# Firmware Scenario enum order is independent of the dashboard menu order.
COMMANDS = dict(
    zip(
        "healthy drag imbalance winding heat fan sensor dropout jam brownout bias".split(),
        (bytes([key]) for key in b"0123456789b"),
        strict=True,
    )
)


def open_port(name):
    return serial.Serial(name, 115200, timeout=0.12, write_timeout=1)


def rows(port, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        raw = port.readline(192)
        if not raw or not raw.endswith(b"\n"):
            continue
        line = raw.decode("ascii", "replace").strip()
        if line and line[0].isdigit() and line.count(",") == 14:
            yield line


def recording(lines):
    return parse(HEADER + "\n" + "\n".join(lines))


def capture(name, seconds):
    with open_port(name) as port:
        time.sleep(2)
        port.reset_input_buffer()
        return recording(rows(port, seconds))


def verify(d, case, *, hardware=False):
    """Check external symptoms rather than the injected flag in the simulator."""
    elapsed = (d["ms"] - d["ms"][0]) / 1000
    faults = d["faults"].astype(int)
    before = (elapsed > 3.5) & (elapsed < 4.5)
    running = d["state"] == 1
    # HIL starts from a deliberate local STOP, clears and arms by 1.2 s.
    start = 1.5 if hardware else 0
    check = {
        "covers_test": bool(elapsed[-1] >= 18),
        "regulated_before_fault": bool(
            before.sum() > 70
            and running[before].all()
            and abs(d["rpm"][before].mean() - 1800) < 35
        ),
        "no_early_trip": bool(not faults[(elapsed >= start) & (elapsed < 4.8)].any()),
        "zero_drive_on_trip": bool((d["duty"][faults != 0] == 0).all()),
    }
    expected = {
        "sensor": 2,
        "dropout": 1,
        "heat": 4,
        "fan": 32,
        "brownout": 64,
        "jam": 8,
    }
    if case in expected:
        mask = expected[case]
        hit = np.flatnonzero(((faults & mask) != 0) & (elapsed >= start))
        limit = {"fan": 13, "heat": 12, "dropout": 5.15}.get(case, 5.12)
        check["trip_within_limit"] = bool(len(hit) and elapsed[hit[0]] <= limit)
        check["latched"] = bool(len(hit) and (faults[hit[0] :] & mask).all())
    else:
        check["continuous_run"] = bool(
            running[elapsed > 3.5].all() and not faults[elapsed >= start].any()
        )
        check["tracking"] = bool(abs(d["rpm"][-100:].mean() - 1800) < 35)
    if hardware:
        gaps = np.diff(d["ms"])
        check["gateway_cadence"] = bool(
            abs(np.median(gaps) - 10) <= 1
            and np.mean((gaps >= 6) & (gaps <= 14)) >= 0.98
        )
        checks = np.diff(d["seq"][elapsed > 2]) % 256
        check["pair_continuity"] = bool(
            (checks != 1).sum() <= (3 if case == "dropout" else 0)
        )
    return check


def query(port, prefix, ch):
    port.reset_input_buffer()
    port.write(ch)
    deadline = time.monotonic() + 1.5
    while time.monotonic() < deadline:
        line = port.readline(192).decode("ascii", "replace").strip()
        if line.startswith(prefix):
            return line
    raise RuntimeError(f"No {prefix} response on {port.port}")


def run_hil(plant, controller, gateway, cases, out, trials=1):
    """Require positive identity checks. No physical drive role is supported."""
    if not 1 <= trials <= 12:
        raise ValueError("Select 1 to 12 trial seeds")
    if len({plant, controller, gateway}) != 3:
        raise ValueError("Three distinct ports required")
    out.mkdir(parents=True, exist_ok=False)
    summary = {}
    with ExitStack() as stack:
        p, c, g = [
            stack.enter_context(open_port(name))
            for name in (plant, controller, gateway)
        ]
        time.sleep(2.5)
        for node, role in ((p, "plant"), (c, "controller"), (g, "gateway")):
            if query(node, "ID ", b"?") != "ID " + role:
                raise RuntimeError("Unexpected role, aborting HIL")
        try:
            for n, name in ((n, case) for n in range(trials) for case in cases):
                key = name if trials == 1 else f"{name}-{n:02d}"
                p.write(bytes([65 + n]))
                c.write(b"x")
                time.sleep(0.15)
                g.reset_input_buffer()
                p.write(COMMANDS[name])
                start = time.monotonic()
                log = []
                cleared = armed = False
                for line in rows(g, 24):
                    log.append(line)
                    elapsed = time.monotonic() - start
                    if not cleared and elapsed > 0.6:
                        c.write(b"c")
                        cleared = True
                    if not armed and elapsed > 1.15:
                        c.write(b"a")
                        armed = True
                c.write(b"x")
                counters = query(p, "TIMING ", b"!").split()
                ticks, late, miss, errors = map(int, counters[1:])
                d = recording(log)
                write_csv(d, out / (key + ".csv"))
                checks = verify(d, name, hardware=True)
                checks["no_missed_deadlines"] = (
                    late == miss == errors == 0 and ticks >= 2300
                )
                summary[key] = {
                    "seed": 42 + n * 345678901,
                    "checks": checks,
                    "ticks": ticks,
                    "overruns": late,
                    "command_misses": miss,
                    "tx_failures": errors,
                }
                (out / "hil.json").write_text(json.dumps(summary, indent=2) + "\n")
        finally:
            c.write(b"x")
    return summary
