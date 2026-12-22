"""Passive process image import and timing checks. Serial bench is explicit only."""

import statistics
import struct
from collections import defaultdict

from ..fleet.store import code, note
from ..neuro.commission import commission, replies
from . import flag, items, number, whole

FORMATS = {"i16": "h", "u16": "H", "u32": "I", "i32": "i", "f32": "f"}
ORDER = {"EtherCAT": "<", "PROFINET": ">", "EtherNet/IP": "<"}


def decode(spec):
    stamps = []
    values = {}
    master = code(spec["master"])
    max_offset = whole(spec["max_offset_ns"], 0, 10**9)
    for row in items(spec["frames"], 1, 50):
        if row["protocol"] not in ORDER or not flag(row["good"]):
            raise ValueError("Invalid process image")
        if not flag(row["locked"]) or row["master"] != master:
            raise ValueError("Missing common PTP lock")
        diff = whole(row["offset_ns"], -max_offset, max_offset)
        t = whole(row["local_ns"], 0, 2**63 - 1) - diff
        if t < 0:
            raise ValueError("Invalid corrected timestamp")
        stamps.append(t)
        raw = bytes.fromhex(note(row["hex"], 8192))
        if len(raw) != whole(row["length"], 1, 4096):
            raise ValueError("Truncated or padded frame")
        used = set()
        for channel in items(row["channels"], 1, 128):
            tag = note(channel["tag"], 256)
            fmt = FORMATS.get(channel["format"])
            if not fmt or tag in values:
                raise ValueError("Unsupported scalar or repeated tag")
            start = whole(channel["at"], 0, len(raw))
            order = channel.get("order", ORDER[row["protocol"]])
            if order not in ("<", ">"):
                raise ValueError("Unknown byte order")
            end = start + struct.calcsize(order + fmt)
            if end > len(raw) or used.intersection(range(start, end)):
                raise ValueError("Check approved byte offsets")
            used.update(range(start, end))
            value = number(struct.unpack_from(order + fmt, raw, start)[0], -1e12)
            values[tag] = dict(
                t=t // 10**9,
                quality="Good",
                value=value * number(channel.get("scale", 1), 1e-12, 1e9),
            )
    skew = max(stamps) - min(stamps)
    if skew > whole(spec["max_skew_ns"], 0, 10**9):
        raise ValueError("Clock-aligned sample skew exceeded")
    return dict(values=values, skew_ns=skew, master=master, corrected_ns=stamps)


def deadlines(spec):
    tasks = defaultdict(list)
    for event in items(spec["events"], 2, 100000):
        release = whole(event["release_us"], 0, 10**16)
        start = whole(event["start_us"], release, 10**16)
        end = whole(event["end_us"], start, 10**16)
        tasks[code(event["task"])].append((release, start, end))
    out = []
    if set(tasks) != set(spec["tasks"]):
        raise ValueError("Missing or unknown task")
    for key, events in tasks.items():
        task = spec["tasks"][key]
        period = whole(task["period_us"], 1, 10**9)
        deadline = whole(task["deadline_us"], 1, 10**9)
        jitter = [b[0] - a[0] - period for a, b in zip(events, events[1:])]
        if (
            not jitter
            or min(jitter) <= -period
            or any(b[1] < a[2] for a, b in zip(events, events[1:]))
        ):
            raise ValueError("Need ordered, non-overlapping task observations")
        response = [e - r for r, s, e in events]
        out.append(
            dict(
                task=key,
                count=len(events),
                max_jitter_us=max(map(abs, jitter)),
                max_response_us=max(response),
                max_dispatch_us=max(s - r for r, s, e in events),
                max_elapsed_us=max(e - s for _, s, e in events),
                misses=sum(t > deadline for t in response),
                large_gaps=sum(j >= period for j in jitter),
            )
        )
    return out


def bench(device=None):
    runs = [commission(seed, device) for seed in (31, 53, 89)]
    times = []
    targets = set()
    for line in replies(["BENCH"] * 5, device):
        tag, target, n, elapsed, digest, scratch = line.split()
        if (tag, n, digest, scratch) != ("B", "2048", "2384739281", "24") or int(
            elapsed
        ) <= 0:
            raise ValueError("Unexpected benchmark result")
        targets.add(target)
        times.append(int(elapsed) / 2048)
    if (
        len(times) != 5
        or len(targets) != 1
        or not targets <= ({"ESP32", "STM32H7"} if device else {"Host"})
    ):
        raise ValueError("Check bench identity and completeness")
    return dict(
        target=targets.pop(),
        passed=all(x["passed"] for x in runs),
        cycles=times,
        median_us=statistics.median(times),
        activations_bytes=24,
        cases=sum(x["frames"] for x in runs),
        runs=runs,
    )
