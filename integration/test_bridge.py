"""Use real local MQTT, OPC UA and Modbus transports. Mock only the historian."""

import asyncio
import json
import socket
import struct
import unittest
from unittest.mock import patch

import httpx
from amqtt.broker import Broker
from asyncua import Client, ua
from fastapi.testclient import TestClient

from lab.bridge import HOST, TOPIC, Feed, api, modbus, mqtt, opc, sample, write_influx
from lab.data import simulate


def free():
    with socket.socket() as s:
        s.bind((HOST, 0))
        return s.getsockname()[1]


class Bridge(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        # Avoid tracing thousands of internal server setup callbacks in debug mode.
        asyncio.get_running_loop().set_debug(False)

    def setUp(self):
        self.feed = Feed()
        self.row = sample(simulate("healthy"), -1, "simulation")
        self.feed.put(self.row)

    def test_api(self):
        with self.assertRaises(ValueError):
            api(self.feed, "weak")
        token = "x" * 30
        c = TestClient(api(self.feed, token))
        self.assertEqual(c.get("/v1/sample").status_code, 401)
        headers = {"Authorization": "Bearer " + token}
        self.assertEqual(c.get("/v1/sample", headers=headers).json(), self.row)
        self.assertEqual(c.post("/v1/sample", headers=headers).status_code, 405)
        self.feed.updated -= 10
        self.assertEqual(c.get("/v1/sample", headers=headers).status_code, 503)

    async def test_modbus(self):
        async with await asyncio.start_server(
            lambda r, w: modbus(r, w, self.feed), HOST, 0
        ) as server:
            r, w = await asyncio.open_connection(
                HOST, server.sockets[0].getsockname()[1]
            )

            async def request(fn, start, count):
                w.write(struct.pack(">HHHBBHH", 55, 0, 6, 1, fn, start, count))
                tid, proto, n, uid = struct.unpack(">HHHB", await r.readexactly(7))
                self.assertEqual((tid, proto, uid), (55, 0, 1))
                return await r.readexactly(n - 1)

            try:
                data = await request(4, 0, 8)
                self.assertEqual(data[:2], bytes([4, 16]))
                self.assertEqual(int.from_bytes(data[2:4], "big"), self.row["rpm"])
                self.assertEqual(await request(6, 0, 2), bytes([134, 1]))
                self.assertEqual(await request(4, 7, 2), bytes([132, 2]))
                self.feed.updated -= 10
                self.assertEqual(await request(4, 1, 1), bytes([132, 4]))
            finally:
                w.close()
                await w.wait_closed()

    async def test_opc(self):
        port = free()
        async with opc(port) as update:
            await update(self.row)
            async with Client(f"opc.tcp://{HOST}:{port}/ecu/") as client:
                idx = await client.get_namespace_index("urn:ecu:twin:lab")
                rpm = client.get_node(ua.NodeId("rpm", idx))
                self.assertEqual(await rpm.read_value(), self.row["rpm"])
                with self.assertRaises(ua.UaStatusCodeError):
                    await rpm.write_value(42.0)
                await update(None)
                self.assertEqual(
                    await client.get_node(ua.NodeId("valid", idx)).read_value(), 0
                )

    async def test_mqtt(self):
        port = free()
        broker = Broker(
            {
                "listeners": {"default": {"type": "tcp", "bind": f"{HOST}:{port}"}},
                "plugins": {
                    "amqtt.plugins.authentication.AnonymousAuthPlugin": {
                        "allow_anonymous": True
                    }
                },
            }
        )
        await broker.start()
        client = None
        try:
            client = mqtt(port)
            loop = asyncio.get_running_loop()
            sub = asyncio.Event()
            msg = loop.create_future()
            client.on_subscribe = lambda *_: loop.call_soon_threadsafe(sub.set)
            client.on_message = lambda c, u, m: loop.call_soon_threadsafe(
                msg.set_result, m.payload
            )
            for _ in range(60):
                if client.is_connected():
                    break
                await asyncio.sleep(0.05)
            client.subscribe(TOPIC, qos=1)
            await asyncio.wait_for(sub.wait(), 4)
            client.publish(TOPIC, json.dumps(self.row), qos=1, retain=False)
            self.assertEqual(json.loads(await asyncio.wait_for(msg, 4)), self.row)
        finally:
            if client:
                client.disconnect()
                await asyncio.to_thread(client.loop_stop)
            await broker.shutdown()

    async def test_influx(self):
        def handle(req):
            self.assertEqual(req.headers["authorization"], "Token local")
            self.assertIn(b"source=simulation rpm=", req.content)
            self.assertEqual(req.url.path, "/api/v2/write")
            return httpx.Response(204)

        with patch.dict("os.environ", {"INFLUX_TOKEN": "local"}):
            async with httpx.AsyncClient(
                transport=httpx.MockTransport(handle)
            ) as client:
                await write_influx(client, self.row)
