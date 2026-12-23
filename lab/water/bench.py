"""P1 receiver. Preserve original bytes and require every frame in a study."""

import binascii
import hashlib
import statistics

from ..works import items, series, whole

KEYS = ("rpm", "kw", "head_m", "flow_m3h", "vibration_mg", "case_c")


def acquire(port, path, frames):
    import serial

    whole(frames, 1, 36000)
    with path.open("xb") as raw, serial.Serial(port, 230400, timeout=4) as uart:
        uart.reset_input_buffer()
        for i in range(frames + 20):
            line = uart.readline(112)
            if not line:
                raise ValueError("No P1 data")
            if not line.startswith(b"P1,") and not raw.tell() and i < 20:
                continue
            raw.write(line)
            frames -= 1
            if not frames:
                return
        raise ValueError("Incomplete capture")


def decode(raw, profile):
    lo, hi = (series(profile[k], 6, 400, 2650) for k in ("mv_low", "mv_high"))
    zero = series(profile["zero"], 6, -100, 1e5)
    span = series(profile["span"], 6, 1e-8, 1e6)
    if any(b - a < 500 for a, b in zip(lo, hi)):
        raise ValueError("Insufficient calibration range")
    if not raw or len(raw) > 4_032_000 or not raw.endswith(b"\n"):
        raise ValueError("Invalid P1 length")
    records = []
    last_t = last_seq = 0
    for i, line in enumerate(raw[:-1].split(b"\n")):
        body, _, check = line.rstrip(b"\r").rpartition(b",")
        if len(line) > 110 or check != b"%04X" % binascii.crc_hqx(body, 0xFFFF):
            raise ValueError(f"P1 checksum at {i}")
        tag, *v = body.split(b",")
        if tag != b"P1" or len(v) != 9 or not all(n.isdigit() for n in v):
            raise ValueError("Invalid P1 fields")
        t, seq, *mv, flags = map(int, v)
        if (
            flags
            or max(t, seq) > 0xFFFFFFFF
            or i
            and ((seq - last_seq) % 2**32 != 1 or not 85 <= (t - last_t) % 2**32 <= 115)
        ):
            raise ValueError(f"P1 continuity or board flags at {i}")
        last_t, last_seq = t, seq
        row = dict(ms=t, seq=seq)
        for k, x, a, b, z, m in zip(KEYS, mv, lo, hi, zero, span):
            if not a <= x <= b:
                raise ValueError(f"Outside {k} calibration at {i}")
            row[k] = z + (x - a) * m / (b - a)
            if k != "case_c" and row[k] < 0:
                raise ValueError(f"Negative {k}")
        records.append(row)
    return records


def qualify(raw, profile):
    rows = decode(raw, profile)
    errors = series(profile["uncertainty"], 6, 1e-9)
    limits = series(profile["tolerance"], 6, 1e-9)
    end = 0
    windows = []
    duties = set()
    for j, w in enumerate(items(profile["windows"], 3, 100)):
        start = whole(w["start"], end, len(rows))
        end = start + whole(w["count"], 20, len(rows) - start)
        ref = series(w["reference"], 6, -100)
        if j == 0 and any(ref[:2]) or j and min(ref[:4]) <= 0:
            raise ValueError("Require stationary then loaded references")
        duties.add(ref[0])
        values = {k: statistics.mean(r[k] for r in rows[start:end]) for k in KEYS}
        worst = {
            k: max(abs(r[k] - v) for r in rows[start:end]) + u
            for k, v, u in zip(KEYS, ref, errors)
        }
        failures = [k for k, limit in zip(KEYS, limits) if worst[k] > limit]
        if j and (
            min(list(values.values())[:4]) <= 0
            or values["flow_m3h"] * values["head_m"] * 9.80665 / 3600 > values["kw"]
        ):
            failures.append("power balance")
        windows.append(
            dict(
                start=start,
                count=end - start,
                mean=values,
                guarded_error=worst,
                failed=failures,
            )
        )
    if len(duties) < 3:
        raise ValueError("Require distinct reference speeds")
    return dict(
        instrument=profile["instrument"],
        sha256=hashlib.sha256(raw).hexdigest(),
        frames=len(rows),
        within_limits=not any(w["failed"] for w in windows),
        windows=windows,
    )
