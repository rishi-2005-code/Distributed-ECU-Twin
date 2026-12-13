"""Local observation gateway. No serial command, CAN TX or control endpoints."""

import asyncio
import json
import os
import secrets
import struct
import time
from contextlib import AsyncExitStack, asynccontextmanager
from urllib.parse import urlencode

import numpy as np

from .data import parse, simulate

HOST = "127.0.0.1"
FIELDS = ("rpm", "temp_c", "bus_v", "bus_a", "duty", "state", "faults", "valid", "ms")
TOPIC = "ecu/lab/v1/sample"


def sample(d, i, source):
    record = {k: float(d[k][i]) for k in FIELDS}
    if not record["valid"]:
        for k in FIELDS[:4]:
            record[k] = None
    return {"source": source, **record}


class Feed:
    def __init__(self):
        self.updated = 0
        self.value = None

    def put(self, value):
        self.value = value
        self.updated = time.monotonic()

    def get(self):
        if self.value is None or time.monotonic() - self.updated > 1.5:
            return None
        return self.value


def api(feed, token):
    from fastapi import FastAPI, Header, HTTPException

    if len(token) < 24:
        raise ValueError("Provide an ECU_API_TOKEN of 24 or more characters")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.get("/v1/sample")
    def read(authorization: str = Header(default="")):
        if not secrets.compare_digest(
            authorization.encode(), ("Bearer " + token).encode()
        ):
            raise HTTPException(status_code=401)
        value = feed.get()
        if value is None:
            raise HTTPException(status_code=503, detail="Stale or missing sample")
        return value

    return app


def registers(row):
    scales = (1, 100, 1000, 1000, 1000, 1, 1, 1)
    return [round((row[k] or 0) * s) & 65535 for k, s in zip(FIELDS, scales)]


async def modbus(reader, writer, feed):
    """Unit 1, read input registers (04) only."""

    async def read(n):
        return await asyncio.wait_for(reader.readexactly(n), 5)

    try:
        while True:
            tid, proto, n, unit = struct.unpack(">HHHB", await read(7))
            if proto != 0 or unit != 1 or not 2 <= n <= 254:
                break
            msg = await read(n - 1)
            fn = msg[0]
            row = feed.get()
            if fn != 4:
                resp = bytes([fn | 128, 1])
            elif len(msg) != 5:
                resp = bytes([132, 3])
            elif row is None:
                resp = bytes([132, 4])
            else:
                start, count = struct.unpack(">HH", msg[1:])
                if count == 0 or count > 125:
                    resp = bytes([132, 3])
                elif start + count > 8:
                    resp = bytes([132, 2])
                else:
                    fields = registers(row)[start : start + count]
                    resp = bytes([4, count * 2]) + struct.pack(
                        ">" + count * "H", *fields
                    )
            writer.write(struct.pack(">HHHB", tid, 0, len(resp) + 1, 1) + resp)
            await writer.drain()
    except (asyncio.TimeoutError, asyncio.IncompleteReadError, ConnectionError):
        pass
    finally:
        writer.close()


@asynccontextmanager
async def opc(port):
    from asyncua import Server, ua

    server = Server()
    await server.init()
    server.set_endpoint(f"opc.tcp://{HOST}:{port}/ecu/")
    server.set_security_policy([ua.SecurityPolicyType.NoSecurity])
    idx = await server.register_namespace("urn:ecu:twin:lab")
    obj = await server.nodes.objects.add_object(idx, "Drive")
    variables = {k: await obj.add_variable(ua.NodeId(k, idx), k, 0.0) for k in FIELDS}
    source = await obj.add_variable(ua.NodeId("source", idx), "source", "offline")

    async def update(row):
        await variables["valid"].write_value(0.0)
        for k in FIELDS:
            if k != "valid":
                await variables[k].write_value(float((row or {}).get(k) or 0))
        await source.write_value(row["source"] if row else "offline")
        if row:
            await variables["valid"].write_value(float(row["valid"]))

    async with server:
        yield update


def mqtt(port):
    import paho.mqtt.client as paho

    client = paho.Client(paho.CallbackAPIVersion.VERSION2)
    client.max_queued_messages_set(10)
    client.connect(HOST, port, 15)
    client.loop_start()
    return client


def influx(row):
    # Source is a fixed application label and no credentials enter the URL.
    pairs = ",".join(f"{k}={row[k]}" for k in FIELDS if row[k] is not None)
    return f"ecu,source={row['source']} {pairs}"


async def write_influx(client, row, container=False):
    host = "influx" if container else HOST
    params = urlencode({"org": "ecu", "bucket": "lab"})
    response = await client.post(
        f"http://{host}:8086/api/v2/write?{params}",
        content=influx(row),
        headers={
            "Authorization": "Token " + os.environ["INFLUX_TOKEN"],
            "Content-Type": "text/plain",
        },
    )
    response.raise_for_status()


async def bridge(args):
    import httpx
    import uvicorn

    from .server import Live

    if args.influx and os.environ.get("ECU_COMPOSE") == "1":
        from pathlib import Path

        os.environ["INFLUX_TOKEN"] = Path("/write/token").read_text().strip()
    if args.influx and not os.environ.get("INFLUX_TOKEN"):
        raise ValueError("Set INFLUX_TOKEN")
    token = os.environ.get("ECU_API_TOKEN", "")
    feed = Feed()
    app = api(feed, token)
    live = Live(args.device) if args.device else None
    data = (
        None
        if live
        else parse(args.csv.read_text())
        if args.csv
        else simulate(args.case)
    )
    source = "usb" if live else "replay" if args.csv else "simulation"
    async with AsyncExitStack() as stack:
        await stack.enter_async_context(
            await asyncio.start_server(
                lambda r, w: modbus(r, w, feed), HOST, args.modbus
            )
        )
        update = await stack.enter_async_context(opc(args.opc))
        client = await stack.enter_async_context(
            httpx.AsyncClient(trust_env=False, timeout=1.0)
        )
        pub = mqtt(args.mqtt) if args.mqtt else None
        if pub:
            stack.callback(pub.loop_stop)
            stack.callback(pub.disconnect)
        server = uvicorn.Server(
            uvicorn.Config(app, host=HOST, port=args.port, access_log=False)
        )
        service = asyncio.create_task(server.serve())
        start = time.monotonic()
        try:
            while not service.done():
                if live:
                    try:
                        row = sample(live.get(), -1, source)
                    except ValueError:
                        row = None
                else:
                    t = (time.monotonic() - start) * 1000
                    stamps = data["ms"]
                    t = t % (stamps[-1] - stamps[0] + 10) + stamps[0]
                    index = int(np.searchsorted(stamps, t, side="right") - 1)
                    row = (
                        sample(data, index, source)
                        if t - stamps[index] < 1000
                        else None
                    )
                feed.put(row)
                await update(row)
                if pub:
                    pub.publish(TOPIC, json.dumps(row), qos=1, retain=False)
                if args.influx and row:
                    try:
                        await write_influx(
                            client, row, os.environ.get("ECU_COMPOSE") == "1"
                        )
                    except httpx.HTTPError:
                        print(
                            "Historian unavailable. Dropping this observation.",
                            flush=True,
                        )
                await asyncio.sleep(0.25)
        finally:
            await update(None)
            server.should_exit = True
            await service
