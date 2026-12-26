"""Three replicas per reading. Each node ID identifies one stable database."""

import hashlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException
import json
from types import MappingProxyType

from node import FIELD, PATH, decode, valid_value


class Unavailable(RuntimeError):
    """There were too few responses. Some writes may already be durable."""


class Conflict(RuntimeError):
    """At least one replica has a different reading for this key."""


@dataclass(frozen=True)
class Report:
    value: int | None
    copies: tuple[str, ...]
    missing: tuple[str, ...]
    offline: tuple[str, ...]
    repaired: tuple[str, ...] = ()


def request(port, path, value=None):
    conn = HTTPConnection("127.0.0.1", port, timeout=1.5)
    try:
        if value is None:
            conn.request("GET", path)
        else:
            conn.request("PUT", path, json.dumps({FIELD: value}), {"Content-Type": "application/json"})
        reply = conn.getresponse()
        raw = reply.read(1024)
        if reply.status in (200, 201):
            found = decode(raw)
            if value is not None and found != value:
                raise Conflict("unexpected acknowledgement")
            return "stored", found
        if reply.status == 409:
            raise Conflict("conflicting sample at " + path)
        if reply.status == 404 and value is None:
            return "missing", None
        return "offline", None
    except (HTTPException, OSError, ValueError):
        return "offline", None
    finally:
        conn.close()


class Cluster:
    replicas = 3
    quorum = 2

    def __init__(self, ports):
        if len(ports) < self.replicas or len(set(ports.values())) != len(ports):
            raise ValueError("need at least three distinct node ports")
        for name, port in ports.items():
            if not isinstance(name, str) or not name or type(port) is not int or not 1 <= port <= 65535:
                raise ValueError("invalid node identifier or port")
        self.ports = MappingProxyType(dict(ports))

    @staticmethod
    def path(device, sequence):
        path = f"/samples/{device}/{sequence}"
        if not isinstance(device, str) or type(sequence) is not int or not PATH.fullmatch(path):
            raise ValueError("invalid sample key")
        return path

    def owners(self, device, sequence):
        path = self.path(device, sequence)

        def weight(name):
            return hashlib.blake2b((path + "|" + name).encode(), digest_size=16).digest(), name

        return tuple(sorted(self.ports, key=weight, reverse=True)[:self.replicas])

    def _send(self, owners, path, value):
        with ThreadPoolExecutor(max_workers=self.replicas) as pool:
            pending = {n: pool.submit(request, self.ports[n], path, value) for n in owners}
            return {n: future.result() for n, future in pending.items()}

    def write(self, device, sequence, value):
        if not valid_value(value):
            raise ValueError("invalid vibration value")
        answers = self._send(self.owners(device, sequence), self.path(device, sequence), value)
        copies = tuple(n for n, (state, _) in answers.items() if state == "stored")
        if len(copies) < self.quorum:
            raise Unavailable(f"only {len(copies)} write acknowledgements; retry the same sample")
        return Report(value, copies, (), tuple(n for n in answers if n not in copies))

    def read(self, device, sequence):
        path = self.path(device, sequence)
        owners = self.owners(device, sequence)
        answers = self._send(owners, path, None)
        offline = {n for n, (state, _) in answers.items() if state == "offline"}
        found = {v for state, v in answers.values() if state == "stored"}
        if len(found) > 1:
            raise Conflict("replicas disagree; manual reconciliation required")
        if len(owners) - len(offline) < self.quorum:
            raise Unavailable("fewer than two read responses")
        missing = {n for n, (state, _) in answers.items() if state == "missing"}
        if not found:
            return Report(None, (), tuple(sorted(missing)), tuple(sorted(offline)))

        value = found.pop()
        repaired = set()
        if missing:
            for name, (state, _) in self._send(missing, path, value).items():
                if state == "stored":
                    repaired.add(name)
                else:
                    offline.add(name)
        copies = tuple(n for n in owners if n not in offline)
        return Report(value, copies, tuple(sorted(missing - repaired)),
                      tuple(sorted(offline)), tuple(sorted(repaired)))
