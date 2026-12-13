# Passive CAN breakout, revision 01

![KiCad top view of the bare board](hub.png)

The 66 × 30 mm board joins four short connections on one isolated laboratory CAN trunk. It has no power feed, isolation barrier, transceiver, surge protection, motor circuitry or safety function. Keep load and motor currents off the board. H, L and G identify CAN high, CAN low and the common signal reference of this isolated segment.

| Designator | Quantity | Part or connection |
|---|---|---|
| J1–J4 | 4 | 2.54 mm straight 1 × 3 headers, pins 1 H, 2 L and 3 G |
| R1 | 1 | 120 Ω, 1%, axial through-hole, 7.62 mm pitch, verify dissipation for intended use |
| JP1 | 1 | 2.54 mm 1 × 2 header and removable shorting link |
| H1–H4 | 4 | 3.2 mm non-plated holes for M3 hardware |

All H pins share one net, as do L and G. JP1 places R1 across H and L. Populate a terminator only at a trunk end, counting any existing terminations. See the [bench guide](../../docs/hardware.md) for checks. This board has no controlled-impedance guarantee. Verify pin orientation, continuity, isolation from power, mechanical fit and signal integrity on the actual assembly before use.

Open [hub.kicad_pcb](hub.kicad_pcb) with KiCad 10. The board is the design source. [The generator](../../tools/hub.py) uses the KiCad 10 Python bindings and stock Linux footprint paths. Regeneration replaces the board and creates new UUIDs. [The tray](tray.scad) is an open-top, unqualified cable carrier with 4 mm bosses. It provides no environmental protection. Run `make pcb` from the repository root with KiCad 10 and OpenSCAD to run DRC, export Gerbers and drill data, and render the tray to STL under `build/fab`. Inspect those files before any fabrication. The exported geometry has had no physical fit test.
