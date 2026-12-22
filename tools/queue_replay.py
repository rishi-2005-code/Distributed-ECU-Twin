"""Accelerated one-minute fixture with a durable queue and in-memory collector."""

import json
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from lab.fleet import edge
from lab.fleet.store import Store


def replay():
    n = 30 * 24 * 60
    # Keep this fixture out of site databases. No network sockets or credentials.
    site = Store()
    device = "fixture"
    site.call(
        "register",
        dict(
            id="P1",
            name="Test",
            family="Fixture",
            site="Simulation",
            expected_seconds=60,
        ),
    )
    secret = edge.pair(site, device, "P1", 1)
    retries = set()
    last = int(time.time()) - 60
    first = last - (n - 1) * 60

    class Loopback:
        status = 200

        def __init__(self, *args, **kwargs):
            pass

        def request(self, method, path, body, headers):
            self.reply = edge.receive(site, headers["X-Device"], headers["X-MAC"], body)
            self.stamp = json.loads(body)["t"]

        def getresponse(self):
            return self

        def read(self, cap):
            if (self.stamp - first) % (5 * 86400) == 0 and self.stamp not in retries:
                retries.add(self.stamp)
                raise ConnectionError("Fixture drops acknowledgement after commit")
            return self.reply

        def close(self):
            pass

    try:
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "queue.db"
            q = edge.Spool(path)
            try:
                for k in range(n):
                    q.put(
                        device,
                        first + 60 * k,
                        1,
                        dict(
                            rpm=1470 + k % 3,
                            temp_c=48,
                            vibration_mg=8 + k % 5,
                            kw=1.5,
                            amps=3.8,
                            seconds=60,
                        ),
                    )
                    if k == n // 2:
                        q.db.close()
                        q = edge.Spool(path)
                count = q.db.execute("SELECT count(*) FROM spool").fetchone()[0]
                if (
                    count != n
                    or q.db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                ):
                    raise RuntimeError("Queue check failed")
                with (
                    patch.dict(os.environ, FLEET_QUEUE_DAYS="31"),
                    patch.object(edge, "HTTPSConnection", Loopback),
                ):
                    while q.db.execute("SELECT 1 FROM spool LIMIT 1").fetchone():
                        try:
                            q.send(device, secret, "https://fixture.invalid/edge")
                        except ConnectionError:
                            if len(retries) > 6:
                                raise
                received = site.one(
                    "SELECT count(*) n,min(t) first,max(t) last FROM samples"
                )
                if received != dict(n=n, first=first, last=last) or len(retries) != 6:
                    raise RuntimeError("Missing or repeated data")
                return dict(
                    days_simulated=30,
                    interval_s=60,
                    stored=count,
                    delivered=received["n"],
                    queue_reopens=1,
                    lost_acknowledgements=len(retries),
                    duplicate_rows=0,
                    remaining=0,
                    scope="Accelerated synthetic timestamps on one host. SQLite disk queue, in-memory receiver and loopback transport. No network availability, field endurance or power-loss claim.",
                )
            finally:
                q.db.close()
    finally:
        site.db.close()


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
