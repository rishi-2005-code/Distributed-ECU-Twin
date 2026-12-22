# NeuroTwin Industrial Intelligence | Gateway Link 01

![Low voltage gateway adapter](link.png)

This is a passive low-voltage harness for reviewing a logger and a separately isolated adapter. J1 and J2 use two JST XH B4B-XH-A vertical headers at 2.5 mm pitch. The four straight-through connections are logic reference, host TX, host RX and adapter enable. TP1–TP4 expose the same signals. The connectors carry 3.3 V logic only. There is no power supply, transceiver, isolation, surge or reverse connection protection on this board. Keep it off field wiring, drives and safety circuits. For a passive monitor, leave the transmit and enable conductors unpopulated and use a receiver-only isolated module with its own enforced receive mode.

* Board size is 76 × 36 mm. Four 3.2 mm holes are on 68 × 28 mm centres. Check the physical header, harness, polarity, logic levels, serial timing and clearances before assembly.
* The 108 × 56 × 39 mm shell takes four M3 board fasteners and four M3 full-depth cover fasteners with separate insulation and nuts. The board underside is 10 mm above the outer bottom. The open cable slots require independent strain relief. Verify the fitted plug height, bend radius and print tolerances.
* Run `make gateway-cad` with KiCad 10, OpenSCAD, NumPy and trimesh. The editable board is the source. `tools/gateway_board.py` regenerates it using KiCad 10 Python bindings and Linux footprint paths. Regeneration changes UUIDs. Mesh checks cover nominal dimensions, topology and hole counts. Gerbers and drills are for engineering review.
* Record serials, inspection, continuity, isolation of the external interface, environmental limits, EMC, ESD, temperature, vibration, ingress and endurance results before considering field use. No unit has been physically qualified or assigned an enclosure rating.
