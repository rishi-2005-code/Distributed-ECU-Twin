"""Loopback-only read-only dashboard. Browser controls select synthetic cases only."""

import json
import threading
import time
from collections import deque
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import numpy as np

from .adaptive import history
from .assistant import cards
from .data import COLS, FAULTS, ROOT, SCENARIOS, simulate
from .health import fit, forecast, predict
from .qualification import diagnostics
from .rotating import experiments
from .serialio import open_port, recording, rows
from .twin import Motor, observe, spectrum, windows

DEFAULT_MOTOR = Motor()


@lru_cache(maxsize=1)
def extensions():
    return dict(
        pumps=experiments(),
        notes=cards(),
        reports={
            k: json.loads((ROOT / "reports" / f"{k}.json").read_text())
            for k in ("hydraulics", "life", "bearings")
        },
    )


def payload(d, source, motor=DEFAULT_MOTOR):
    twin = observe(d, motor)
    ends, x = windows(d, twin)
    estimates = predict(x)
    for i, end in enumerate(ends):
        freq, mag = spectrum(
            d["accel_mg"][end - 99 : end + 1],
            (d["ms"][end] - d["ms"][end - 99]) / 99000,
        )
        estimates[i].update(
            idx=int(end),
            rms=round(float(x[i, 6]), 2),
            freq=round(float(freq[mag.argmax()]), 2),
            step=float(freq[1]),
            mag=mag.round(2).tolist(),
            eta=forecast(x[: i + 1], ends[: i + 1], d["ms"]),
        )
    model = {
        k: [None if np.isnan(v) else round(float(v), 4) for v in values]
        for k, values in twin.items()
    }
    return {
        "source": source,
        "raw": {k: d[k].tolist() for k in COLS},
        "model": model,
        "estimates": estimates,
        "adaptive": history(d, motor),
        "diagnostics": diagnostics(d),
    }


class Live:
    def __init__(self, device):
        self.queue = deque(maxlen=6000)
        self.lock = threading.Lock()
        self.error = ""
        self.last = 0
        self.device = device
        threading.Thread(target=self.read, daemon=True).start()

    def read(self):
        try:
            with open_port(self.device) as port:
                last = -1
                while True:
                    for row in rows(port, 1):
                        stamp = int(row.split(",")[0])
                        with self.lock:
                            if stamp <= last:
                                self.queue.clear()
                            self.queue.append(row)
                            self.last = time.monotonic()
                        last = stamp
        except (OSError, ValueError) as e:
            self.error = str(e)

    def get(self):
        if self.error:
            raise ValueError("Gateway disconnected. Check the USB port and restart.")
        with self.lock:
            lines = list(self.queue)
        if not lines:
            raise ValueError("Waiting for the first gateway frame")
        if time.monotonic() - self.last > 1:
            raise ValueError("Gateway silent. Display frozen at the last sample.")
        return recording(lines)


def serve(port, record=None, device=None, motor=DEFAULT_MOTOR):
    fit()
    live = Live(device) if device else None

    @lru_cache(maxsize=6)
    def run(case, rpm):
        if case not in SCENARIOS or rpm not in (1450, 1650, 1800, 2000, 2150):
            raise ValueError("Invalid simulation")
        return payload(simulate(case, rpm=rpm), "Simulation", motor)

    saved = payload(record, "Recording", motor) if record is not None else None

    from .fleet.demo import demo
    from .fleet.http import Routes

    training = demo()

    class Handler(Routes, BaseHTTPRequestHandler):
        store = training
        collector = False

        def reply(self, body, content="application/json", status=200):
            if isinstance(body, dict):
                body = json.dumps(body, allow_nan=False, separators=(",", ":")).encode()
            self.send_response(status)
            self.send_header("Content-Type", content)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'",
            )
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.headers.get("Host") not in (
                f"127.0.0.1:{port}",
                f"localhost:{port}",
            ):
                self.send_error(403)
                return
            if self.path.startswith("/fleet/"):
                return self.fleet_get()
            path = urlsplit(self.path)
            options = parse_qs(path.query)
            try:
                if path.path == "/config":
                    self.reply(
                        {
                            "cases": SCENARIOS,
                            **extensions(),
                            "faults": FAULTS,
                            "record": saved is not None,
                            "live": live is not None,
                        }
                    )
                elif path.path == "/run":
                    case = options.get("case", ["drag"])[0]
                    if case == "live" and live:
                        self.reply(payload(live.get(), "Live USB", motor))
                    elif case == "record" and saved:
                        self.reply(saved)
                    else:
                        self.reply(run(case, int(options.get("rpm", [1800])[0])))
                elif path.path in ("/", "/app.js", "/style.css"):
                    name, mime = {
                        "/": ("index.html", "text/html; charset=utf-8"),
                        "/app.js": ("app.js", "text/javascript"),
                        "/style.css": ("style.css", "text/css"),
                    }[path.path]
                    self.reply((ROOT / "web" / name).read_bytes(), mime)
                else:
                    self.send_error(404)
            except (ValueError, OverflowError) as err:
                self.reply({"error": str(err)}, status=400)
            except (BrokenPipeError, ConnectionResetError):
                pass

    with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
        print(f"Dashboard ready at http://127.0.0.1:{port}", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
