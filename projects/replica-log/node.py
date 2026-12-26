"""Loopback storage node for immutable synthetic sensor readings."""

import argparse
import json
import re
import sqlite3
from http.server import BaseHTTPRequestHandler, HTTPServer

PATH = re.compile(r"/samples/([A-Za-z0-9_-]{1,48})/(0|[1-9][0-9]{0,14})")
FIELD = "vibration_um_s"


def valid_value(n):
    return type(n) is int and 0 <= n <= 1_000_000_000


def decode(raw):
    obj = json.loads(raw)
    if type(obj) is not dict or set(obj) != {FIELD} or not valid_value(obj[FIELD]):
        raise ValueError("expected one nonnegative integer vibration reading")
    return obj[FIELD]


def open_db(path):
    db = sqlite3.connect(path)
    db.execute("PRAGMA journal_mode=WAL")
    db.execute("PRAGMA synchronous=FULL")
    db.execute("""
        CREATE TABLE IF NOT EXISTS samples(
            device TEXT NOT NULL,
            seq INTEGER NOT NULL,
            value INTEGER NOT NULL CHECK (value BETWEEN 0 AND 1000000000),
            PRIMARY KEY (device,seq)
        ) WITHOUT ROWID
    """)
    return db


def lookup(db, key):
    row = db.execute("SELECT value FROM samples WHERE device=? AND seq=?", key).fetchone()
    return None if row is None else row[0]


def put(db, key, value):
    # Return success only after the transaction commits. A lost response
    # can be retried with the same key, including after a process restart.
    with db:
        added = db.execute(
            "INSERT INTO samples VALUES(?,?,?) ON CONFLICT(device,seq) DO NOTHING",
            (*key, value),
        ).rowcount
        if added:
            return 201
        return 200 if lookup(db, key) == value else 409


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def respond(self, status, data):
        payload = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def serve(self, writing):
        match = PATH.fullmatch(self.path)
        if not match:
            return self.respond(400, {"error": "invalid device or sequence"})
        key = (match[1], int(match[2]))
        try:
            if writing:
                sizes = self.headers.get_all("Content-Length", [])
                if len(sizes) != 1 or "Transfer-Encoding" in self.headers:
                    return self.respond(400, {"error": "expected one content length"})
                size = int(sizes[0])
                if not 0 < size <= 256:
                    return self.respond(413, {"error": "expected 1 to 256 bytes"})
                raw = self.rfile.read(size)
                if len(raw) != size:
                    return self.respond(400, {"error": "truncated body"})
                value = decode(raw)
                status = put(self.server.db, key, value)
                if status == 409:
                    return self.respond(status, {"error": "key already has another value"})
                return self.respond(status, {FIELD: value})
            value = lookup(self.server.db, key)
            if value is None:
                return self.respond(404, {"error": "missing"})
            return self.respond(200, {FIELD: value})
        except (ValueError, RecursionError):
            return self.respond(400, {"error": "invalid input"})
        except sqlite3.Error:
            return self.respond(503, {"error": "storage unavailable"})

    def do_GET(self):
        self.serve(False)

    def do_PUT(self):
        self.serve(True)


class Server(HTTPServer):
    def get_request(self):
        conn, address = super().get_request()
        conn.settimeout(2)
        return conn, address


def run(path, port):
    with Server(("127.0.0.1", port), Handler) as server:
        server.db = open_db(path)
        try:
            print(server.server_port, flush=True)
            server.serve_forever()
        finally:
            server.db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    run(args.database, args.port)
