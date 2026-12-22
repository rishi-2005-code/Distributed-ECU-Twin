"""Check closed solids, drill and layer outputs, then package for design review."""

from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import trimesh

root = Path("build/bench")
review = []


def require(cond, message):
    if not cond:
        raise ValueError(message)


for name, size, holes in [
    ("base", [240, 140, 4], 21),
    ("cover", [112, 100, 52], 4),
    ("riser", [8, 30, 6], 2),
]:
    p = root / (name + ".stl")
    obj = trimesh.load_mesh(p)
    require(obj.is_volume and obj.body_count == 1, "Bad solid " + name)
    require(
        np.allclose(obj.extents, size) and obj.euler_number == 2 - 2 * holes,
        "Check dimensions and through holes on " + name,
    )
    print(name, size, holes, "holes", round(obj.volume), "mm3")
    review.append(p)
review.append(root / "base.dxf")
for suffix in [
    "-B_Cu.gbl",
    "-F_Cu.gtl",
    "-F_Mask.gts",
    "-B_Mask.gbs",
    "-F_Silkscreen.gto",
    "-B_Silkscreen.gbo",
    "-Edge_Cuts.gm1",
    "-job.gbrjob",
    ".drl",
]:
    review.append(root / "pcb" / ("sensor-link" + suffix))
review.append(root / "pcb/drc.rpt")
with ZipFile("build/review-files.zip", "w", ZIP_DEFLATED, compresslevel=9) as z:
    for entry in review:
        require(entry.stat().st_size > 0, "Empty file " + str(entry))
        z.write(entry, entry.relative_to(root))
    z.writestr(
        "REVIEW.txt",
        "Unbuilt educational concept. Check actual parts, isolation, mounting, cable access, guarding and protection before fabrication or power. Dimensions in mm. See hardware/bench/README.md in NeuroTwin Industrial Intelligence.\n",
    )
