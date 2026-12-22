"""Read one configured, quality-checked observation. No PLC writes or discovery."""

import asyncio
import time
from urllib.parse import urlsplit

from ..fleet.analysis import LIMITS, REQUIRED, number, reading
from ..fleet.edge import Spool
from ..fleet.store import code, count, note


def mapping(cfg):
    tags = cfg["tags"]
    code(cfg["device"])
    count(cfg["version"])
    number(cfg["seconds"], 1, 86400)
    if (
        not set(REQUIRED) - {"seconds"} <= tags.keys()
        or set(tags) - set(LIMITS)
        or "seconds" in tags
    ):
        raise ValueError("Check PLC fields and interval")
    ids = [note(t["node"], 256) for t in tags.values()]
    if len(set(ids)) != len(tags):
        raise ValueError("Assign each tag to a single measurement")
    return ids


async def opc(cfg):
    from asyncua import Client, ua
    from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256

    ids = mapping(cfg)
    endpoint = urlsplit(cfg["url"])
    if (
        endpoint.scheme != "opc.tcp"
        or not endpoint.hostname
        or endpoint.username is not None
        or endpoint.query
        or endpoint.fragment
    ):
        raise ValueError("Use one approved OPC UA endpoint without user info")
    cli = Client(cfg["url"], timeout=8)
    cli.application_uri = note(cfg.get("application_uri", "urn:neurotwin:pilot"))
    await cli.set_security(
        SecurityPolicyBasic256Sha256,
        certificate=note(cfg["cert"]),
        private_key=note(cfg["key"]),
        server_certificate=note(cfg["server_cert"]),
        mode=ua.MessageSecurityMode.SignAndEncrypt,
    )
    async with cli:
        values = await cli.read_attributes([cli.get_node(n) for n in ids])
        result = {}
        for n, v in zip(ids, values, strict=True):
            if (
                not v.StatusCode
                or not v.StatusCode.is_good()
                or not v.SourceTimestamp
                or not v.SourceTimestamp.tzinfo
                or v.Value is None
            ):
                raise ValueError("Bad or undated PLC value")
            result[n] = dict(
                t=int(v.SourceTimestamp.timestamp()),
                quality="Good",
                value=v.Value.Value,
            )
        return result


def queue(cfg, values, path):
    if set(values) != set(mapping(cfg)):
        raise ValueError("Snapshot differs from approved tag list")
    point = {"seconds": cfg["seconds"]}
    stamps = []
    for field, tag in cfg["tags"].items():
        data = values[tag["node"]]
        if data["quality"] != "Good" or type(data["t"]) is not int:
            raise ValueError("Need a good timestamped scalar")
        stamps.append(data["t"])
        point[field] = number(data["value"], -1e12) * number(
            tag.get("factor", 1), 1e-12
        ) + number(tag.get("offset", 0), -1e9)
    t = max(stamps)
    if t - min(stamps) > number(
        cfg.get("skew_s", 1), 0, min(10, cfg["seconds"])
    ) or not -5 <= time.time() - t <= number(cfg.get("max_age_s", 60), 1, 86400):
        raise ValueError("Stale or skewed PLC snapshot")
    reading(point)
    q = Spool(path)
    try:
        added = q.put(cfg["device"], t, cfg["version"], point)
        n, oldest, size = q.db.execute(
            "SELECT count(*),min(t),max(length(payload)) FROM spool WHERE device=?",
            (cfg["device"],),
        ).fetchone()
        return dict(
            device=cfg["device"],
            added=added,
            queued=n,
            oldest=oldest,
            t=t,
            payload_bytes_30d=int(size * 2592000 / cfg["seconds"]),
        )
    finally:
        q.db.close()


async def sample(cfg):
    return await asyncio.wait_for(opc(cfg), timeout=30)
