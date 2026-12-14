"""Dry commissioning, synthetic CAN FD timing and passive record checks."""

import hashlib
import itertools
import random
import subprocess
import time
from collections import Counter

from ..data import ROOT

LOOP = ROOT / "build/line_loop"
ROLES = {0x130: "primary", 0x138: "standby", 0x180: "levels"}
SIZES = (0, 1, 2, 3, 4, 5, 6, 7, 8, 12, 16, 20, 24, 32, 48, 64)


def monitor(records, approved, period=10000):
    """Inspect normalized, local capture records. No socket or bus interface."""
    last = {}
    findings = []
    for idx, r in enumerate(records):
        codes = []
        src = ROLES.get(r["id"])
        ts, seq = r["us"], r["seq"]
        if (
            any(type(v) is not int or v < 0 for v in (ts, seq, r["id"], r["bytes"]))
            or seq > 255
        ):
            raise ValueError("Invalid capture record")
        if not src:
            codes.append("unregistered source")
        if r["bytes"] not in SIZES:
            codes.append("unexpected payload size")
        if r["profile"] != approved:
            codes.append("configuration mismatch")
        if src in last:
            t, s = last[src]
            elapsed = ts - t
            if elapsed < 0.8 * period:
                codes.append("early or repeated")
            if elapsed > 1.2 * period:
                codes.append("heartbeat gap")
            if seq != (s + 1) % 256:
                codes.append("sequence discontinuity")
        if src:
            last[src] = ts, seq
        if codes:
            findings.append(dict(index=idx, source=src, us=ts, flags=codes))
    return dict(
        records=len(records),
        findings=findings,
        counts=dict(Counter(c for f in findings for c in f["flags"])),
    )


def bus(profile="line-v1", loss=4, period=10000, arbitration=500000, data=2000000):
    """Synchronized periodic transmission, identifier priority, no bit stuffing."""
    if (
        type(loss) is not int
        or not 0 <= loss <= 10
        or period <= 0
        or arbitration <= 0
        or data <= 0
    ):
        raise ValueError("Invalid link assumptions")
    records = []
    packets = [("RESET-VOTER", "V -2 0 0")]
    busy = 0
    finish = 0
    for tick in range(32):
        now = tick * period
        observed = [-1, -1]
        for i, key in enumerate(sorted(ROLES)):
            if (i == 0 and 5 <= tick < 5 + loss) or (tick == 24 and i < 2):
                continue
            length = (16, 16, 32)[i]
            # Approximate nominal and higher-rate phases in microseconds.
            use = round(1e6 * (36 / arbitration + (length * 8 + 30) / data))
            finish = max(finish, now) + use
            busy += use
            tag = "unapproved" if tick == 18 and i == 1 else profile
            records.append(dict(id=key, seq=tick, us=finish, bytes=length, profile=tag))
            if i < 2 and finish <= now + period and tag == profile:
                observed[i] = 9 if tick == 20 and i == 1 else 5
        packets.append(("H %d %d %d" % (tick, *observed), None))
    review = monitor(records, profile, period)
    return packets, dict(
        utilization=busy / (32 * period),
        deadline_overrun_us=max(0, finish - 32 * period),
        **review,
    )


def cases(seed=31, n=512):
    """Cross thresholds and operating limits. Expected results derived from the contract."""
    rng = random.Random(seed)
    probes = itertools.product(
        [0, 359, 360, 719, 720, 1439],
        [-1, 0, 1, 3, 5, 7, 15],
        [0, 4, 5, 22, 23, 64, 65, 79, 80, 92, 93, 100],
        [0, 89, 90, 100],
    )
    matrix = list(probes)
    rng.shuffle(matrix)
    for ix, (t, s, b, c) in enumerate(matrix[:n]):
        node = rng.randrange(5)
        off = ix % 16
        prior = rng.randrange(16)
        peak = rng.randrange(2)
        strategy = rng.randrange(3)
        request = "Q %d %d %d %d %d %d %d %d %d" % (
            node,
            t,
            s,
            b,
            c,
            off,
            prior,
            peak,
            strategy,
        )
        pumps = [v for v in [1, 2] if not off & v]
        cutters = [v for v in [4, 8] if not off & v]
        if (t // 360) % 2:
            pumps.reverse()
            cutters.reverse()
        invalid = s not in (0, 1, 3, 7, 15)
        alarms = (
            int(invalid)
            + 2 * (not pumps)
            + 4 * (not cutters)
            + 8 * (b >= 93)
            + 16 * (c >= 90)
        )
        run = 0
        if pumps and not invalid and b < 93:
            trigger = 7 if peak and strategy else 3
            maintain = 3 if peak and strategy else 1
            if s == 15 and b < 80:
                run += sum(pumps)
            elif s >= trigger or (prior & 3 and s >= maintain):
                run += pumps[0]
        if (
            cutters
            and c < 90
            and (b >= (65 if peak and strategy == 2 else 23) or (prior & 12 and b > 4))
        ):
            run += cutters[0]
        yield (
            request,
            "R %d %d %d %d"
            % (node, t, run & (2 ** (node - 1) if node else 15), alarms),
        )


def replies(requests, device=None):
    if not device:
        text = subprocess.check_output(
            [LOOP], input="\n".join(requests) + "\n", text=True, timeout=8
        ).splitlines()
        if not text or text.pop(0) != "ID process-hil-v1":
            raise ValueError("Wrong parser")
        return text
    import serial

    with serial.Serial(device, 230400, timeout=0.6, write_timeout=1) as port:
        end = time.monotonic() + 10
        while time.monotonic() < end:
            port.write(b"ID\n")
            if port.readline(100).strip() == b"ID process-hil-v1":
                break
        else:
            raise ValueError("Expected isolated line_hil board")
        time.sleep(0.15)
        port.reset_input_buffer()
        out = []
        for q in requests:
            port.write((q + "\n").encode("ascii"))
            out.append(port.readline(100).decode("ascii").strip())
        return out


def commission(seed=31, device=None):
    batch, stats = bus()
    # Frozen expectation for the four missing primary frames, divergent opinions
    # and dual dropout. No expected result comes from the implementation under test.
    owners = [1] * 5 + [0, 2, 2, 2, 2, 2] + [1] * 9 + [0, 0, 0, 1, 0] + [1] * 7
    batch[1:] = [
        (q, "V %d %d %d" % (i, owners[i], 5 if owners[i] else 0))
        for i, (q, _) in enumerate(batch[1:])
    ]
    matrix = list(cases(seed))
    exercise = batch + matrix
    raw = replies([q for q, _ in exercise], device)
    mismatches = []
    for i, ((q, want), actual) in enumerate(
        zip(exercise, raw + [None] * max(0, len(exercise) - len(raw)))
    ):
        if want != actual:
            mismatches.append(dict(case=i, input=q, expected=want, received=actual))
    if len(raw) > len(exercise):
        mismatches.append(dict(extra=len(raw) - len(exercise)))
    return dict(
        source="serial HIL" if device else "host firmware loop",
        seed=seed,
        edge_cases=len(matrix),
        frames=len(raw),
        passed=not mismatches,
        mismatch_count=len(mismatches),
        first_failure=mismatches[0] if mismatches else None,
        owners=[
            int(v.split()[2])
            if len(v.split()) == 4 and v.split()[2] in ("0", "1", "2")
            else -1
            for v in raw[1:33]
        ],
        transcript=hashlib.sha256("\n".join(raw).encode()).hexdigest(),
        bus=stats,
    )
