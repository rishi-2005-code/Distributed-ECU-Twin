"""Prepare the reproducible lab results shown beside unfilled site checks."""

import hashlib
import json
import re
from zipfile import ZipFile

from lab.data import ROOT
from lab.fleet.store import Store
from lab.pilot.ledger import value


def comparison(after):
    # Deliberately artificial, isolated and never submitted to the evidence ledger.
    site = Store(demo=True)
    try:
        site.register(
            dict(
                id="EXAMPLE",
                name="Illustration",
                family="Example",
                site="Fixture",
                kind="pump",
            )
        )
        split = 1704067200
        for i in range(48):
            site.add(
                "EXAMPLE",
                split + (i - 23) * 3600,
                dict(
                    seconds=3600,
                    kw=4 if i < 24 else after,
                    rpm=1470 + i % 3,
                    load_pct=65,
                    head_m=12,
                    flow_m3h=10,
                    temp_c=40,
                    vibration_mg=10,
                    amps=8,
                ),
                "simulation",
            )
        return value(
            site, "EXAMPLE", dict(intervention=split, days=1, cost=120, tariff=8.1)
        )
    finally:
        site.db.close()


def generate():
    root = ROOT / "hardware/gateway"
    with ZipFile(root / "review-files.zip") as z:
        drc = z.read("drc.rpt").decode()

    def count(label):
        return int(re.search(r"Found (\d+) " + label, drc).group(1))

    queue = json.loads((ROOT / "reports/queue-replay.json").read_text())
    return dict(
        design=dict(
            board_sha256=hashlib.sha256(
                (root / "gateway.kicad_pcb").read_bytes()
            ).hexdigest(),
            drc_violations=count("DRC violations"),
            unconnected=count("unconnected pads"),
        ),
        commercial=dict(reduction=comparison(3), increase=comparison(5)),
        deployment=queue,
        scope="Engineering examples only. These records never count as field approvals.",
    )


if __name__ == "__main__":
    print(json.dumps(generate(), indent=2))
