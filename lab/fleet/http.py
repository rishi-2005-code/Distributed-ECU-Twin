"""Loopback operator UI and a separate TLS-only device receiver."""

import json
import logging
import os
import sqlite3
import ssl
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import qrcode
from qrcode.image.svg import SvgPathImage

from ..data import ROOT
from . import network
from .edge import receive
from .security import identify, login, logout
from .store import code, dump


class Routes:
    def fleet_reply(self, data, status=200, mime="application/json"):
        if not isinstance(data, bytes):
            data = dump(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; style-src 'self' 'unsafe-inline'",
        )
        self.end_headers()
        self.wfile.write(data)

    def permitted(self):
        port = self.server.server_port
        hosts = (f"127.0.0.1:{port}", f"localhost:{port}")
        host = self.headers.get("Host")
        origin = os.getenv("FLEET_ORIGIN", "")
        if origin and not self.store.demo:
            parsed = urlsplit(origin)
            if (
                parsed.scheme == "https"
                and parsed.netloc == host
                and not parsed.path
                and self.headers.get("Origin") in (None, origin)
            ):
                return True
        return host in hosts and self.headers.get("Origin") in (None, "http://" + host)

    def fleet_get(self):
        if not self.permitted():
            return self.send_error(403)
        q = urlsplit(self.path)
        name = q.path.removeprefix("/fleet/")
        if name == "oem/v1/equipment":
            from ..water.access import feed

            try:
                params = parse_qs(q.query, strict_parsing=True, max_num_fields=2)
                if set(params) - {"after", "limit"} or any(
                    len(v) != 1 for v in params.values()
                ):
                    raise ValueError("Invalid parameters")
                return self.fleet_reply(
                    feed(
                        self.store,
                        self.headers.get("Authorization", ""),
                        params.get("after", [""])[0],
                        int(params.get("limit", ["20"])[0]),
                    )
                )
            except PermissionError:
                return self.fleet_reply({"error": "Access denied"}, 403)
            except ValueError:
                return self.fleet_reply({"error": "Check pagination"}, 400)
        if name == "info":
            from ..pilot.tenants import identity

            return self.fleet_reply(
                {"demo": self.store.demo, **({} if self.store.demo else identity())}
            )
        if name == "tag":
            try:
                k = code(parse_qs(q.query)["id"][0])
            except (KeyError, ValueError):
                return self.send_error(400)
            base = os.getenv(
                "FLEET_PASSPORT_URL", "http://" + self.headers["Host"] + "/fleet/"
            )
            if not base.startswith(
                ("https://", "http://127.0.0.1:", "http://localhost:")
            ):
                return self.send_error(400)
            img = qrcode.make(base + "#" + k, image_factory=SvgPathImage)
            return self.fleet_reply(img.to_string(), mime="image/svg+xml")
        if name == "three.js":
            import gzip

            return self.fleet_reply(
                gzip.decompress((ROOT / "web/fleet/vendor/three.js.gz").read_bytes()),
                mime="text/javascript",
            )
        mime = {
            "water.js": "text/javascript",
            "engineering.js": "text/javascript",
            "industry.js": "text/javascript",
            "works.js": "text/javascript",
            "neuro.js": "text/javascript",
            "": "text/html; charset=utf-8",
            "line.js": "text/javascript",
            "planning.js": "text/javascript",
            "app.js": "text/javascript",
            "style.css": "text/css",
            "scene.js": "text/javascript",
        }
        if not self.store.demo:
            if name == "mobile/":
                name = "mobile/index.html"
            mime.update(
                {
                    "mobile/index.html": "text/html; charset=utf-8",
                    "mobile/field.js": "text/javascript",
                    "mobile/sw.js": "text/javascript",
                    "mobile/icon.svg": "image/svg+xml",
                    "mobile/app.css": "text/css",
                    "mobile/app.webmanifest": "application/manifest+json",
                }
            )
        if name not in mime:
            return self.send_error(404)
        return self.fleet_reply(
            (ROOT / "web" / "fleet" / (name or "index.html")).read_bytes(),
            mime=mime[name],
        )

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length", "0"))
            if (
                not 0 < n <= (8192 if self.collector else 512000)
                or self.headers.get_content_type() != "application/json"
            ):
                return self.send_error(400)
            if self.collector:
                if self.path not in ("/edge", "/sites"):
                    return self.send_error(404)
                is_site = self.path == "/sites"
                try:
                    data = (network.receive if is_site else receive)(
                        self.store,
                        self.headers.get("X-Site" if is_site else "X-Device"),
                        self.headers.get("X-MAC", ""),
                        self.rfile.read(n),
                    )
                except (PermissionError, ValueError, KeyError, TypeError) as exc:
                    network.record_rejection(
                        self.store, "site" if is_site else "device", exc
                    )
                    raise
                return self.fleet_reply(data, mime="application/octet-stream")
            if (
                self.path != "/fleet/api"
                or not self.permitted()
                or self.headers.get("X-Fleet") != "1"
            ):
                return self.send_error(403)
            body = json.loads(self.rfile.read(n))
            op = code(body["op"])
            p = body.get("params", {})
            if not isinstance(p, dict):
                raise ValueError("Use object parameters")
            if op == "login" and not self.store.demo:
                return self.fleet_reply(
                    login(self.store, p["user"], p["password"], p["otp"])
                )
            token = self.headers.get("Authorization", "").removeprefix("Bearer ")
            user, role = identify(self.store, token)
            if op == "logout":
                logout(self.store, token)
                return self.fleet_reply({})
            return self.fleet_reply(self.store.call(op, p, user, role))
        except PermissionError as err:
            return self.fleet_reply({"error": str(err)}, 403)
        except (
            KeyError,
            IndexError,
            TypeError,
            ArithmeticError,
            json.JSONDecodeError,
            UnicodeError,
            AttributeError,
            RecursionError,
        ):
            return self.fleet_reply({"error": "Invalid request"}, 400)
        except ValueError as err:
            return self.fleet_reply({"error": str(err)}, 400)


def server(store, port, listen="127.0.0.1", cert=None, key=None):
    if (not cert or not key) and (listen != "127.0.0.1" or cert or key):
        raise ValueError("Use loopback or a separate TLS collector")

    class Handler(Routes, BaseHTTPRequestHandler):
        collector = bool(cert)

        def do_GET(self):
            if self.collector or not self.path.startswith("/fleet/"):
                return self.send_error(404)
            return self.fleet_get()

        def log_message(self, *args):
            pass

    Handler.store = store

    class SiteServer(ThreadingHTTPServer):
        reports = None
        report_due = 0.0
        due = 0.0

        def service_actions(self):
            if self.reports and time.monotonic() >= self.report_due:
                self.report_due = time.monotonic() + 60
                try:
                    from .report import daily

                    daily(store, self.reports)
                except (OSError, ValueError, sqlite3.Error):
                    logging.exception("Periodic engineering report failed")
            if not store.demo and time.monotonic() >= self.due:
                self.due = time.monotonic() + 2
                try:
                    store.tick()
                except sqlite3.Error:
                    logging.exception("Communication watchdog scan failed")

    http = SiteServer((listen, port), Handler)
    if cert:
        ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(cert, key)
        http.socket = ctx.wrap_socket(http.socket, server_side=True)
    return http
