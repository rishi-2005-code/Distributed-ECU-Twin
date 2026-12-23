"""Build a review-only mechanical and board package. No local measurements."""

import csv
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path("build/water")
FILES = ["carrier.step", "plate.stl", "placement.csv", "drc.txt"]
LAYERS = "B_Cu.gbl F_Cu.gtl B_Mask.gbs F_Mask.gts B_Paste.gbp F_Paste.gtp B_Silkscreen.gbo F_Silkscreen.gto Edge_Cuts.gm1 job.gbrjob"
INTRO = """# NeuroTwin Industrial Intelligence • P1 drawing review

Engineering prototype only. No board has been validated by this export.
Do not release to fabrication or connect to a machine on the basis of these files alone.

The STEP model is the bare board. STL dimensions are in mm. The mounting
adapter is a dry-side plate. It provides no environmental or personnel protection.
The automatic placement file includes non-assembly features. Filter test pads,
mounting holes and manually fitted connectors before any assembly review.

## Review checklist
- Check the module drawing, pin orientation, actual header height and USB clearance.
- Check board and mounting geometry, component tolerances and drill plating.
- Review the common return, ADC scale, noise, isolation and enclosure with a qualified engineer.
- Use external, isolated and conditioned low-voltage DC instruments only.
- All inputs are 0.5 to 2.5 V. Never attach a drive output, raw current loop or mains.
- Confirm the firmware role, then verify calibration, stopped and loaded readings against traceable instruments.

[Source and bench guide](https://github.com/rishi-2005-code/NeuroTwin-Industrial-Intelligence/tree/main/hardware/pump)
"""


def build():
    with (ROOT / "BOM.csv").open("w", newline="") as f:
        csv.writer(f).writerows(
            [
                ["Quantity", "Reference", "Specification"],
                [1, "U1 external module", "ESP32-DevKitC V4 with male headers"],
                [2, "J2 J3", "19-position 2.54 mm female socket"],
                [6, "J4-J9", "2-position 2.54 mm pin header"],
                [6, "R1-R6", "1 kohm 1 percent 0805"],
                [6, "R7-R12", "100 kohm 1 percent 0805"],
                [6, "C1-C6", "100 nF 16 V X7R 0805"],
                [1, "Carrier", "P1 104 x 55 mm two-layer PCB"],
                [1, "Adapter", "Dry-side mounting plate"],
            ]
        )
    with ZipFile("build/NeuroTwin-P1-Review.zip", "w", ZIP_DEFLATED) as z:
        z.writestr("REVIEW.md", INTRO)
        for name in [
            *FILES,
            "BOM.csv",
            "fab/carrier.drl",
            *("fab/carrier-" + layer for layer in LAYERS.split()),
        ]:
            path = ROOT / name
            if not path.stat().st_size:
                raise ValueError(name)
            z.write(path, name)


if __name__ == "__main__":
    build()
