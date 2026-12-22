"""Package the physical design only after mesh, drill and layer checks."""
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import numpy as np
import trimesh

root=Path("build/gateway")
files=[root/"drc.rpt"]
for part,z,n in (("base",36,8),("lid",3,4)):
    path=root/(part+".stl")
    mesh=trimesh.load_mesh(path)
    if not mesh.is_volume or mesh.body_count!=1 or not np.allclose(mesh.extents,[108,56,z]) or mesh.euler_number!=2-2*n:
        raise ValueError("Review shell geometry "+part)
    print(part,"solid",mesh.extents,n,"mounting holes")
    files.append(path)
for ext in ("gtl","gbl","gts","gbs","gto","gbo","gm1","drl"):
    layers=list((root/"board").glob("*."+ext))
    if not layers or any(p.stat().st_size==0 for p in layers):
        raise ValueError("Missing layer or drill data "+ext)
    files.extend(layers)
with ZipFile("build/NeuroTwin-Gateway-Review.zip","w",compression=ZIP_DEFLATED) as out:
    for path in files:
        out.write(path,str(path.relative_to(root)))
    out.write("hardware/gateway/README.md","README.md")
