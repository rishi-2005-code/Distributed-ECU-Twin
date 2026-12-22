"""Generate a passive monitoring harness using KiCad 10 and its stock libraries."""

from itertools import pairwise
from pathlib import Path

import pcbnew as pcb

board = pcb.BOARD()
mm = pcb.FromMM


def pt(x, y):
    return pcb.VECTOR2I(mm(100 + x), mm(80 + y))


nets = {}
for name in ("GND", "TX", "RX", "EN"):
    nets[name] = pcb.NETINFO_ITEM(board, name)
    board.Add(nets[name])


def add(lib, name, ref, x, y, connections=(), angle=0):
    fp = pcb.FootprintLoad("/usr/share/kicad/footprints/" + lib + ".pretty", name)
    if fp is None:
        raise RuntimeError(name)
    fp.SetReference(ref)
    fp.SetValue(name)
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
for x, ref, label in [(13, "J1", "HOST"), (63, "J2", "ADAPTER")]:
    add(
        "Connector_JST",
        "JST_XH_B4B-XH-A_1x04_P2.50mm_Vertical",
        ref,
        x,
        14,
        tuple(nets),
        -90,
    )
    legend(ref + " " + label, x, 8.2, 1)
for i, pin in enumerate(nets):
    y = 14 + 2.5 * i
    add("TestPoint", "TestPoint_Pad_D1.5mm", "TP" + str(i + 1), 38, y, [pin])
    trace(pin, (13, y), (38, y), (63, y))
    legend(f"{i + 1}  {pin}", 26, y, 1)
    legend(f"{i + 1}  {pin}", 50, y, 1)
legend("NEUROTWIN INDUSTRIAL INTELLIGENCE", 38, 3.7, 1.15)
legend("3V3 LOGIC ONLY   /   NO FIELD BUS", 38, 28.5, 1.0)
legend("GATEWAY LINK   01", 38, 32, 0.9)
pcb.SaveBoard("hardware/gateway/gateway.kicad_pcb", board)
