"""Signed encrypted OPC UA read against a local, disposable simulator."""

import asyncio
import json
import socket
import tempfile
import unittest
from pathlib import Path

from asyncua import Server, ua
from asyncua.crypto.cert_gen import setup_self_signed_certificate
from cryptography.x509.oid import ExtendedKeyUsageOID

from lab.pilot import field, gateway


class Gateway(unittest.IsolatedAsyncioTestCase):
    async def test_signed_tags(self):
        asyncio.get_running_loop().set_debug(False)
        cfg = json.loads(Path("examples/pilot/gateway.json").read_text())
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)

            async def cert(name, uri, use):
                key, crt = root / (name + ".pem"), root / (name + ".der")
                await setup_self_signed_certificate(
                    key, crt, uri, socket.gethostname(), [use], {}
                )
                return str(key), str(crt)

            s = Server()
            await s.init()
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = sock.getsockname()[1]
            cfg["url"] = f"opc.tcp://127.0.0.1:{port}/monitor/"
            s.set_endpoint(cfg["url"])
            serverkey, cfg["server_cert"] = await cert(
                "server", s.get_application_uri(), ExtendedKeyUsageOID.SERVER_AUTH
            )
            cfg["key"], cfg["cert"] = await cert(
                "client", "urn:neurotwin:pilot", ExtendedKeyUsageOID.CLIENT_AUTH
            )
            await s.load_certificate(cfg["server_cert"])
            await s.load_private_key(serverkey)
            s.set_security_policy([ua.SecurityPolicyType.Basic256Sha256_SignAndEncrypt])
            index = await s.register_namespace("urn:neurotwin:monitor")
            nodes = []
            for name, tag in cfg["tags"].items():
                nodes.append(
                    await s.nodes.objects.add_variable(
                        ua.NodeId.from_string(tag["node"]),
                        ua.QualifiedName(name, index),
                        1000.0 if name == "kw" else 10.0,
                    )
                )
            async with s:
                values = await gateway.sample(cfg)
                self.assertEqual(values["ns=2;s=P01.Watts"]["quality"], "Good")
                self.assertEqual(gateway.queue(cfg, values, root / "q.db")["queued"], 1)

                async def update():
                    while True:
                        for node in nodes:
                            await node.write_value(await node.read_value() + 0.01)
                        await asyncio.sleep(0.2)

                job = asyncio.create_task(update())
                try:
                    result = await field.soak(
                        dict(cfg, seconds=2, skew_s=2), root / "stream.sqlite", 3
                    )
                    self.assertEqual(result["samples"], 3)
                finally:
                    job.cancel()
                    await asyncio.gather(job, return_exceptions=True)
