"""Emit a DBC for the isolated Classic CAN network. Lengths are in bits."""

from pathlib import Path

out = [
    'VERSION "2.0"',
    "NS_ :",
    "BS_:",
    "BU_: Controller Plant Monitor Meter Gateway",
    "",
]


def message(name, ident, sender, fields):
    out.append(f"BO_ {ident} {name}: 8 {sender}")
    bit = 0
    for field in fields:
        key, size, *options = field
        scale, unit, sign = options + [1, "", "+"][len(options) :]
        lo, hi = (
            (-(1 << (size - 1)), (1 << (size - 1)) - 1)
            if sign == "-"
            else (0, (1 << size) - 1)
        )
        out.append(
            f' SG_ {key} : {bit}|{size}@1{sign} ({scale},0) [{scale * lo:g}|{scale * hi:g}] "{unit}" Vector__XXX'
        )
        bit += size
    assert bit == 64
    out.append("")


seq = ("Seq", 8)
crc = ("CRC8", 8)
for prefix, offset in [("Hil", 0), ("Bench", 32)]:
    message(
        prefix + "Motion",
        0x101 + offset,
        "Monitor" if offset else "Plant",
        [
            seq,
            ("Speed", 16, 1, "rpm"),
            ("CaseTemp", 16, 0.01, "degC", "-"),
            ("AccelX", 16, 1, "mg", "-"),
            ("Valid", 8),
        ],
    )
    message(
        prefix + "Power",
        0x102 + offset,
        "Meter" if offset else "Plant",
        [
            seq,
            ("BusV", 16, 0.001, "V"),
            ("BusA", 16, 0.001, "A", "-"),
            ("Load", 8, 0.1, "Ohm"),
            ("Fan", 16, 1, "rpm"),
        ],
    )
    for inc, name in enumerate(["Command", "Stop"]):
        message(
            prefix + name,
            0x110 + offset + inc,
            "Controller",
            [
                seq,
                ("State", 8),
                ("Duty", 16, 0.001),
                ("Cooling", 8, 0.01),
                ("Trip", 16),
                ("Request", 8, 10, "rpm"),
            ],
        )
    message(
        prefix + "Condition",
        0x118 + offset,
        "Gateway",
        [
            seq,
            ("Class", 8),
            ("R", 8, 1, "", "-"),
            ("B", 8, 1, "", "-"),
            ("Vibration", 8, 1, "", "-"),
            ("Rms", 16, 1, "mg"),
            crc,
        ],
    )
    for role, sender in enumerate(
        ["Controller", "Monitor", "Gateway", "Plant", "Meter"], 1
    ):
        if (role == 4 and offset) or (role in [2, 5] and not offset):
            continue
        message(
            prefix + sender + "Heartbeat",
            0x180 + role + offset,
            sender,
            [
                seq,
                ("Version", 8),
                ("Peak", 16, 1, "us"),
                ("StackFree", 16, 1, "bytes"),
                ("Loss", 8),
                crc,
            ],
        )
    for ident, name, sender in [
        (0x700, "Request", "Gateway"),
        (0x708, "Reply", "Controller"),
    ]:
        message(
            prefix + "Diagnostic" + name,
            ident + offset,
            sender,
            [
                ("Length", 8),
                ("Service", 8),
                ("Group", 8),
                ("DID", 8),
                ("High", 8),
                ("Low", 8),
                ("Reserved", 16),
            ],
        )
Path("hardware/ecu.dbc").write_text("\n".join(out))
