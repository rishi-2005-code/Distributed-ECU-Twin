"""Generate an unpowered bench CAN breakout using KiCad 10 and its stock libraries."""

from itertools import pairwise
from pathlib import Path

import pcbnew as pcb

board = pcb.BOARD()
mm = pcb.FromMM


def pt(x, y):
    return pcb.VECTOR2I(mm(100 + x), mm(80 + y))


nets = {}
for name in ("CAN_H", "CAN_L", "REF", "TERM"):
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


for a, b in pairwise([(0, 0), (66, 0), (66, 30), (0, 30), (0, 0)]):
    edge = pcb.PCB_SHAPE(board)
    edge.SetShape(pcb.SHAPE_T_SEGMENT)
    edge.SetLayer(pcb.Edge_Cuts)
    edge.SetStart(pt(*a))
    edge.SetEnd(pt(*b))
    edge.SetWidth(mm(0.05))
    board.Add(edge)
for i, (x, y) in enumerate([(4, 4), (62, 4), (4, 26), (62, 26)], 1):
    add("MountingHole", "MountingHole_3.2mm_M3", "H" + str(i), x, y)
lib = "Connector_PinHeader_2.54mm"
coords = [11, 22, 33, 44]
for i, x in enumerate(coords, 1):
    add(
        lib,
        "PinHeader_1x03_P2.54mm_Vertical",
        f"J{i}",
        x,
        12,
        ["CAN_H", "CAN_L", "REF"],
    )
    legend(f"J{i}", x, 9)
    for y, t in zip([12, 14.54, 17.08], ["H", "L", "G"]):
        legend(t, x - 3.2, y)
add(lib, "PinHeader_1x02_P2.54mm_Vertical", "JP1", 51, 12, ["CAN_H", "TERM"], 90)
add(
    "Resistor_THT",
    "R_Axial_DIN0207_L6.3mm_D2.5mm_P7.62mm_Horizontal",
    "R1",
    59,
    12,
    ["TERM", "CAN_L"],
    -90,
)
for y, net in zip([12, 14.54, 17.08], ["CAN_H", "CAN_L", "REF"]):
    trace(net, *[(x, y) for x in coords])
trace("CAN_H", (44, 12), (51, 12))
trace("TERM", (53.54, 12), (59, 12))
trace("CAN_L", (44, 14.54), (53.92, 14.54), (59, 19.62))
legend("JP1", 52, 9)
legend("R1", 59, 9)
legend("120R", 54, 21)
legend("NEUROTWIN INDUSTRIAL INTELLIGENCE  /  CAN 01", 32, 4, 0.92)
legend("SIGNAL ONLY    -    G = REF", 28, 25.5, 1.1)
pcb.SaveBoard(str(Path("hardware/hub/hub.kicad_pcb")), board)
