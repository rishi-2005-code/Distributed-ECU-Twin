"""Generate a 3.3 V sensor harness using KiCad 10 and its stock libraries."""

from itertools import pairwise
from pathlib import Path

import pcbnew as pcb

board = pcb.BOARD()
mm = pcb.FromMM


def pt(x, y):
    return pcb.VECTOR2I(mm(100 + x), mm(80 + y))


nets = {}
for name in ("3V3", "GND", "SDA", "SCL", "TEMP", "TACH"):
    nets[name] = pcb.NETINFO_ITEM(board, name)
    board.Add(nets[name])


def add(lib, name, ref, x, y, connections=(), angle=0):
    fp = pcb.FootprintLoad("/usr/share/kicad/footprints/" + lib + ".pretty", name)
    if fp is None:
        raise RuntimeError(name)
    fp.SetReference(ref)
    fp.SetValue("120R" if ref == "R1" else name)
    fp.SetPosition(pt(x, y))
    fp.SetOrientationDegrees(angle)
    fp.Reference().SetVisible(False)
    fp.Value().SetVisible(False)
    board.Add(fp)
    for i, n in enumerate(connections, 1):
        fp.FindPadByNumber(str(i)).SetNet(nets[n])
    return fp


def trace(net, *points):
    for a, b in pairwise(points):
        tr = pcb.PCB_TRACK(board)
        tr.SetStart(pt(*a))
        tr.SetEnd(pt(*b))
        tr.SetWidth(mm(0.4))
        tr.SetLayer(pcb.F_Cu)
        tr.SetNet(nets[net])
        board.Add(tr)


def legend(s, x, y, size=1):
    obj = pcb.PCB_TEXT(board)
    obj.SetText(s)
    obj.SetPosition(pt(x, y))
    obj.SetLayer(pcb.F_SilkS)
    obj.SetTextSize(pcb.VECTOR2I(mm(size), mm(size)))
    obj.SetTextThickness(mm(0.16))
    board.Add(obj)


for a, b in pairwise([(0, 0), (76, 0), (76, 36), (0, 36), (0, 0)]):
    edge = pcb.PCB_SHAPE(board)
    edge.SetShape(pcb.SHAPE_T_SEGMENT)
    edge.SetLayer(pcb.Edge_Cuts)
    edge.SetStart(pt(*a))
    edge.SetEnd(pt(*b))
    edge.SetWidth(mm(0.05))
    board.Add(edge)
for i, (x, y) in enumerate([(4, 4), (72, 4), (4, 32), (72, 32)], 1):
    add("MountingHole", "MountingHole_3.2mm_M3", "H" + str(i), x, y)
signals = list(nets)
ports = [
    ("ESP", signals),
    ("IMU", signals[:4]),
    ("INA", signals[:4]),
    ("TMP", signals[:2] + ["TEMP"]),
    ("ENC", signals[:2] + ["TACH"]),
]
xs = [12, 25, 38, 51, 64]
for j, (x, (name, pins)) in enumerate(zip(xs, ports), 1):
    add(
        "Connector_PinHeader_2.54mm",
        f"PinHeader_1x0{len(pins)}_P2.54mm_Vertical",
        f"J{j}",
        x,
        10,
        pins,
    )
    legend(f"J{j} {name}", x, 6.5, 0.9)
    for i, pin in enumerate(pins):
        legend(pin, x - 4, 10 + 2.54 * i, 0.8)
for i, pin in enumerate(signals):
    y = 10 + 2.54 * i
    if i < 4:
        trace(pin, *[(x, y) for x in (xs if i < 2 else xs[:3])])
    else:
        x = xs[i - 1]
        trace(pin, (12, y), (x - 2, y), (x, y - 2), (x, 15.08))
legend("NEUROTWIN INDUSTRIAL INTELLIGENCE  /  SENSOR 01", 38, 3, 1)
legend("3V3 SIGNALS ONLY     -     NO MOTOR CURRENT", 38, 30, 1.05)
pcb.SaveBoard(str(Path("hardware/bench/sensor-link.kicad_pcb")), board)
