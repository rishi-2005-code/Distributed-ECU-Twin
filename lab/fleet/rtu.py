"""Read one latched EC01 measurement over a local RS-485 serial adapter."""

import struct

from .analysis import reading

FIELDS = (
    "seconds",
    "rpm",
    "temp_c",
    "ambient_c",
    "vibration_mg",
    "amps",
    "kw",
    "pf",
    "hours",
    "load_pct",
    "flow_m3h",
    "head_m",
)


def crc(data):
    c = 0xFFFF
    for v in data:
        c ^= v
        for _ in range(8):
            c = (c >> 1) ^ 0xA001 if c & 1 else c >> 1
    return c


def query(unit):
    if type(unit) is not int or not 1 <= unit <= 247:
        raise ValueError("Choose one unicast recorder ID")
    frame = bytes((unit, 4, 0, 0, 0, 30))
    return frame + struct.pack("<H", crc(frame))


def decode(data, unit):
    if len(data) != 65 or data[:3] != bytes((unit, 4, 60)) or crc(data):
        raise ValueError("Missing or invalid recorder reply")
    magic, flags, t, *values, mask, reserved = struct.unpack(">HHI12fHH", data[3:-2])
    if magic != 0xEC01 or reserved or mask & ~15:
        raise ValueError("Unsupported recorder format")
    point = {
        k: v
        for i, (k, v) in enumerate(zip(FIELDS, values))
        if i < 8 or mask & (1 << (i - 8))
    }
    point["flags"] = flags
    reading(point)
    return t, point


def poll(s, asset, port, unit):
    import serial

    request = query(unit)
    s.asset(asset)
    with serial.Serial(port, 19200, parity="E", timeout=1, write_timeout=1) as link:
        link.reset_input_buffer()
        link.write(request)
        data = link.read(65)
    t, x = decode(data, unit)
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        result = s.add(asset, t, x, "rtu:" + str(unit))
        s.log("host", "rtu", asset, dict(unit=unit, t=t))
        return result
