"""Passive file adapters. Profiles are explicit to avoid confusing overlapping CAN IDs."""

import csv

from .data import ROOT


def checksum(raw):
    check = 255
    for byte in raw:
        check ^= byte
        for _ in range(8):
            check = ((check << 1) ^ (0x1D if check & 128 else 0)) & 255
    return check ^ 255


def decode(profile, ident, b, dbc=None):
    if profile == "j1939":
        if not 0 <= ident <= 0x1FFFFFFF or len(b) > 8:
            raise ValueError("Expected classic extended ID")
        pf = (ident >> 16) & 255
        return dict(
            priority=ident >> 26,
            source=ident & 255,
            pgn=(ident >> 8) & (0x3FF00 if pf < 240 else 0x3FFFF),
            destination=(ident >> 8) & 255 if pf < 240 else None,
            payload=b.hex(),
        )
    if profile == "canopen":
        states = {0: "boot", 4: "stopped", 5: "operational", 127: "pre-operational"}
        if not 0x701 <= ident <= 0x77F or len(b) != 1 or b[0] not in states:
            raise ValueError("Expected CANopen boot or heartbeat")
        return dict(node=ident - 0x700, state=states[b[0]])
    if profile == "fd":
        if not 0 <= ident <= 0x1FFFFFFF or len(b) not in (
            *range(9),
            12,
            16,
            20,
            24,
            32,
            48,
            64,
        ):
            raise ValueError("Invalid FD frame")
        return dict(payload=b.hex(), length=len(b))
    if profile != "ecu" or len(b) != 8:
        raise ValueError("Expected ECU Classic CAN or known profile")
    if dbc is None:
        import cantools

        dbc = cantools.database.load_file(ROOT / "hardware/ecu.dbc")
    try:
        msg = dbc.get_message_by_frame_id(ident)
    except KeyError as exc:
        raise ValueError("Unknown ECU identifier") from exc
    data = msg.decode(b)
    if "CRC8" in data and checksum(b[:7]) != b[7]:
        raise ValueError("CRC mismatch")
    if "DID" in data:
        if (
            b[:3] not in (b"\x03\x22\xf1", b"\x05\x62\xf1")
            or b[3] not in [160, 161]
            or (b[0] == 5) != (ident in (0x708, 0x728))
        ):
            raise ValueError("Unsupported diagnostic message")
        if b[0] == 5:
            data["value"] = int.from_bytes(b[4:6], "big")
    return dict(name=msg.name, signals=data)


def decode_file(path):
    import cantools

    dbc = cantools.database.load_file(ROOT / "hardware/ecu.dbc")
    result = []
    with path.open() as f:
        for row in csv.DictReader(f):
            ident = int(row["id"], 16)
            result.append(
                {
                    **row,
                    **decode(row["profile"], ident, bytes.fromhex(row["data"]), dbc),
                }
            )
    return result
