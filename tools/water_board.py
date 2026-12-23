"""Generate the six-channel low-voltage DevKitC V4 carrier with KiCad 10."""

from itertools import pairwise
from pathlib import Path

import pcbnew as pcb

board = pcb.BOARD()
nets = {}
root = Path("hardware/pump")


def pos(x, y):
    return pcb.VECTOR2I(pcb.FromMM(100 + x), pcb.FromMM(80 + y))


def pad(fp, n):
    return fp.FindPadByNumber(str(n))


def point(fp, n):
    p = pad(fp, n).GetPosition()
    return round(pcb.ToMM(p.x) - 100, 5), round(pcb.ToMM(p.y) - 80, 5)


def add(lib, foot, ref, x, y, wires, value=None, angle=0):
    f = pcb.FootprintLoad("/usr/share/kicad/footprints/" + lib + ".pretty", foot)
    f.SetReference(ref)
    f.SetValue(value or foot)
    f.SetPosition(pos(x, y))
    f.SetOrientationDegrees(angle)
    f.Reference().SetVisible(False)
    f.Value().SetVisible(False)
    board.Add(f)
    for n, net in wires.items():
        if net not in nets:
            nets[net] = pcb.NETINFO_ITEM(board, net)
            board.Add(nets[net])
        pad(f, n).SetNet(nets[net])
    return f


def path(net, *points, layer=pcb.F_Cu):
    for a, b in pairwise(points):
        if a == b:
            continue
        t = pcb.PCB_TRACK(board)
        t.SetStart(pos(*a))
        t.SetEnd(pos(*b))
        t.SetWidth(pcb.FromMM(0.4 if net == "GND" else 0.3))
        t.SetLayer(layer)
        t.SetNet(nets[net])
        board.Add(t)


def text(s, x, y, size=0.92):
    t = pcb.PCB_TEXT(board)
    t.SetText(s)
    t.SetPosition(pos(x, y))
    t.SetLayer(pcb.F_SilkS)
    t.SetTextSize(pcb.VECTOR2I(pcb.FromMM(size), pcb.FromMM(size)))
    t.SetTextThickness(pcb.FromMM(0.15))
    board.Add(t)


for a, b in pairwise([(0, 0), (104, 0), (104, 55), (0, 55), (0, 0)]):
    e = pcb.PCB_SHAPE(board)
    e.SetShape(pcb.SHAPE_T_SEGMENT)
    e.SetLayer(pcb.Edge_Cuts)
    e.SetStart(pos(*a))
    e.SetEnd(pos(*b))
    e.SetWidth(pcb.FromMM(0.05))
    board.Add(e)
for i, (x, y) in enumerate([(4, 4), (100, 4), (4, 51), (100, 51)], 1):
    add("MountingHole", "MountingHole_3.2mm_M3", f"H{i}", x, y, {})
pins = [36, 39, 34, 35, 32, 33]
socket = ("Connector_PinSocket_2.54mm", "PinSocket_1x19_P2.54mm_Vertical")
left = add(
    *socket,
    "J2",
    67,
    4.5,
    {14: "GND", **{3 + i: f"ADC{p}" for i, p in enumerate(pins)}},
)
add(*socket, "J3", 92.4, 4.5, {})
text("NEUROTWIN  /  PUMP ECU 01", 32, 3, 1.35)
text("DEVKITC V4", 79.7, 15, 1.35)
text("3V3", 71.4, 4.5)
text("GND", 88, 4.5)
text("USB", 79.7, 51, 1.3)
text("SLOW INPUTS ONLY", 79.7, 24)
text("NO DRIVE OUTPUTS", 79.7, 27)
text("USB POWER ONLY", 79.7, 30)
res = ("Resistor_SMD", "R_0805_2012Metric")
for i, label in enumerate(["SPEED", "POWER", "HEAD", "FLOW", "VIB", "CASE"]):
    y = 8 + 7 * i
    net = f"ADC{pins[i]}"
    fp = add(
        "Connector_PinHeader_2.54mm",
        "PinHeader_1x02_P2.54mm_Vertical",
        f"J{i + 4}",
        10,
        y,
        {1: label, 2: "GND"},
    )
    text(f"{i + 1} {label}", 16.5, y - 1.55)
    text("G", 13.4, y + 2.54)
    r = add(*res, f"R{i + 1}", 24, y, {1: label, 2: net}, "1k")
    c = add(
        "Capacitor_SMD",
        "C_0805_2012Metric",
        f"C{i + 1}",
        31,
        y + 1,
        {1: net, 2: "GND"},
        "100n",
        -90,
    )
    b = add(*res, f"R{i + 7}", 37, y + 1, {1: net, 2: "GND"}, "100k", -90)
    test = add("TestPoint", "TestPoint_Pad_D1.5mm", f"TP{i + 1}", 42, y, {1: net})
    text("R" + str(i + 1), 24, y - 1.8)
    text("C" + str(i + 1), 31, y - 1.8)
    text("R" + str(i + 7), 37, y - 1.8)
    text(str(pins[i]), 42, y - 1.8)
    path(label, point(fp, 1), point(r, 1))
    path(net, point(r, 2), point(c, 1), point(b, 1), point(test, 1))
    a, d = point(left, i + 3)
    path(net, (42, y), (45 + 2 * i, y), (61 + i * 0.6, d), (a, d))
    path("GND", point(fp, 2), (26, y + 2.54), point(c, 2), point(b, 2))
    path("GND", point(fp, 2), (7.3, y + 2.54), layer=pcb.B_Cu)
path(
    "GND",
    *((7.3, 10.54 + i * 7) for i in range(6)),
    (7.3, 47.5),
    (55, 47.5),
    (65, 37.52),
    point(left, 14),
    layer=pcb.B_Cu,
)
text("CONDITIONED 0.5 - 2.5 V   /   NO ISOLATION", 34, 51.5, 1.1)
pcb.SaveBoard(str(root / "carrier.kicad_pcb"), board)
