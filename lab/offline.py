"""Create a single local HTML file holding precomputed 1800 RPM experiments."""

import json

from .data import FAULTS, ROOT, SCENARIOS, simulate
from .server import extensions, payload


def build(path):
    web = ROOT / "web"
    html = (web / "index.html").read_text()
    page = html.replace(
        '<link rel="stylesheet" href="/style.css" />',
        "<style>" + (web / "style.css").read_text() + "</style>",
    )
    pack = {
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


if __name__ == "__main__":
    build(ROOT / "build" / "ECU-Demo.html")
