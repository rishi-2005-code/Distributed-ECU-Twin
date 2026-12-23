"""Create a single local HTML file holding precomputed 1800 RPM experiments."""

import gzip
import json

from .data import FAULTS, ROOT, SCENARIOS, simulate
from .server import extensions, payload


def fleet_document():
    import base64

    import qrcode
    from qrcode.image.svg import SvgPathImage

    from .fleet.demo import demo

    store = demo()
    try:
        fleet = store.call("fleet")
        ids = [a["id"] for a in fleet["assets"]]
        tags = {
            k: "data:image/svg+xml;base64,"
            + base64.b64encode(
                qrcode.make("urn:ecu:" + k, image_factory=SvgPathImage).to_string()
            ).decode()
            for k in ids
        }
        obj = dict(
            water=store.call("water", dict(asset="P-001")),
            engineering=store.call("engineering", dict(asset="P-001")),
            industry={k: store.call("industry", dict(asset=k)) for k in ids},
            plant=store.call("plant"),
            neuro=[
                store.call("neuro", spec)
                for spec in (
                    {},
                    {"duration": 180},
                    {"mask": 3, "dc": "winding"},
                    {"mask": 0, "dc": "healthy"},
                    {"mask": 256},
                    {"policy": 1},
                )
            ],
            network=store.call("network"),
            plans={
                k: store.call("operations", dict(site=k))
                for k in ("", "North", "South")
            },
            fleet=fleet,
            passports={k: store.call("passport", dict(asset=k)) for k in ids},
            tags=tags,
            audit=store.call("audit"),
            pilot=store.call("pilot"),
        )
        web = ROOT / "web/fleet"
        html = (
            (web / "index.html")
            .read_text()
            .replace(
                '<link rel="stylesheet" href="style.css" />',
                "<style>" + (web / "style.css").read_text() + "</style>",
            )
        )
        html = html.replace(
            '<script src="scene.js"></script>',
            "<script>window.snapshot="
            + json.dumps(obj, allow_nan=False).replace("<", r"\u003c")
            + ";"
            + (web / "scene.js").read_text()
            + "</script>",
        )
        bundle = gzip.decompress((web / "vendor/three.js.gz").read_bytes()).decode()
        bundle = (
            "/*\n" + (web / "vendor/THREE-LICENSE.txt").read_text() + "\n*/\n" + bundle
        )
        html = html.replace(
            '<script src="three.js"></script>', "<script>" + bundle + "</script>"
        )
        for name in (
            "line",
            "planning",
            "works",
            "neuro",
            "industry",
            "engineering",
            "water",
        ):
            html = html.replace(
                f'<script src="{name}.js"></script>',
                "<script>" + (web / f"{name}.js").read_text() + "</script>",
            )
        return html.replace(
            '<script src="app.js"></script>',
            "<script>" + (web / "app.js").read_text() + "</script>",
        )
    finally:
        store.db.close()


def build(path):
    web = ROOT / "web"
    html = (web / "index.html").read_text()
    page = html.replace(
        '<link rel="stylesheet" href="/style.css" />',
        "<style>" + (web / "style.css").read_text() + "</style>",
    )
    pack = {
        "fleetDocument": fleet_document(),
        "config": {
            "cases": SCENARIOS,
            **extensions(),
            "faults": FAULTS,
            "record": False,
            "live": False,
        },
        "cases": {k: payload(simulate(k), "Offline simulation") for k in SCENARIOS},
    }
    script = (
        "window.offlineData="
        + json.dumps(pack, allow_nan=False, separators=(",", ":")).replace(
            "<", "\\u003c"
        )
        + ";\n"
    )
    script += (web / "app.js").read_text()
    page = page.replace(
        '<script src="/app.js"></script>', "<script>" + script + "</script>"
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(page, encoding="utf-8")
    path.with_name("NeuroTwin-Pump-Twin.html").write_text(
        pack["fleetDocument"].replace("<body>", '<body data-start="water">', 1),
        encoding="utf-8",
    )
    path.with_name("NeuroTwin-Engineering.html").write_text(
        pack["fleetDocument"].replace("<body>", '<body data-start="engineering">', 1),
        encoding="utf-8",
    )
    path.with_name("NeuroTwin-Industrial-Intelligence.html").write_text(
        pack["fleetDocument"].replace("<body>", '<body data-start="neuro">', 1),
        encoding="utf-8",
    )


if __name__ == "__main__":
    build(ROOT / "build" / "NeuroTwin-Industrial-Intelligence-Bench.html")
