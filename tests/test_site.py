import http.client
import json
import ssl
import subprocess
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

import pyotp
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from lab.fleet import edge, security
from lab.fleet.http import server
from lab.fleet.store import Store, dump
from lab.release import digest, sign


@contextmanager
def running(httpd):
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    try:
        yield httpd.server_port
    finally:
        httpd.shutdown()
        thread.join(5)
        httpd.server_close()


class Site(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.s = Store(self.path / "data.db")
        self.addCleanup(self.s.db.close)
        self.s.call("register", dict(id="B1", name="Rig", family="LP", site="A"))
        self.secret = edge.pair(self.s, "sensor", "B1", 1)
        self.t = int(time.time()) - 1
        self.packet = dict(
            t=self.t,
            version=1,
            reading=dict(
                seconds=10, rpm=455, kw=0.00025, amps=0.042, vibration_mg=11, temp_c=26
            ),
        )

    def send(self, packet):
        b = dump(packet).encode()
        return edge.receive(self.s, "sensor", edge.mac(self.secret, b), b)

    def test_receiver(self):
        s = self.s
        with self.assertRaises(PermissionError):
            edge.receive(s, "sensor", "invalid", b"{}")
        self.assertEqual(self.send(self.packet), b"OK")
        self.assertEqual(self.send(self.packet), b"OK")
        self.assertEqual(len(s.recent("B1")), 1)
        with self.assertRaises(ValueError):
            self.send(dict(self.packet, v=1))
        with self.assertRaises(ValueError):
            self.send(dict(self.packet, t=self.t - 604801))
        with self.assertRaises(ValueError):
            self.send(dict(self.packet, version=9, t=self.t + 10))
        s.call("disable", {"device": "sensor"})
        with self.assertRaises(PermissionError):
            self.send(self.packet)
        self.assertNotEqual(edge.pair(s, "sensor", "B1", 1, True), self.secret)

    def test_ota(self):
        priv = Ed25519PrivateKey.generate()
        image, bom, pub, bundle = [
            self.path / name for name in ("image", "sbom", "pub", "sig")
        ]
        pub.write_bytes(
            priv.public_key().public_bytes(
                serialization.Encoding.PEM,
                serialization.PublicFormat.SubjectPublicKeyInfo,
            )
        )
        image.write_bytes(b"\xe9test only")
        bom.write_text(
            dump(
                {
                    "bomFormat": "CycloneDX",
                    "metadata": {
                        "component": {
                            "type": "firmware",
                            "name": "NeuroTwin-Industrial-Intelligence-wireless",
                            "hashes": [{"alg": "SHA-256", "content": digest(image)}],
                        }
                    },
                }
            )
        )
        bundle.write_text(dump(sign(image, "wireless", 2, bom, priv)))

        def stage():
            edge.stage(self.s, "sensor", image, bom, pub, bundle)

        stage()
        get = dict(fetch=2, t=self.t, version=1)
        with self.assertRaises(ValueError):
            self.send(get)
        edge.authorize(self.s, "sensor", 2)
        content, mac = self.send(self.packet).rsplit(b":", 1)
        self.assertEqual(edge.mac(self.secret, content).encode(), mac)
        self.assertEqual(content.decode(), "sensor:2:" + digest(image))
        self.assertEqual(self.send(get), image.read_bytes())
        self.assertEqual(self.send(dict(self.packet, t=self.t + 10, version=2)), b"OK")
        self.assertEqual(self.s.call("devices")[0]["state"], "Reported")
        with self.assertRaises(ValueError):
            stage()
        image.write_bytes(b"altered")
        with self.assertRaises(ValueError):
            stage()

    def test_credentials(self):
        password = "local testing only"
        seed = security.enroll(self.s, "tester", "viewer", password)
        code = pyotp.TOTP(seed).at(self.t)
        with patch("lab.fleet.security.time.time", return_value=self.t):
            res = security.login(self.s, "tester", password, code)
        self.assertEqual(security.identify(self.s, res["token"]), ("tester", "viewer"))
        with self.assertRaises(PermissionError):
            security.login(self.s, "tester", password, code)
        backup = self.path / "data.enc"
        security.backup(self.s, backup, password)
        self.assertNotIn(self.secret.encode(), backup.read_bytes())
        dest = self.path / "new.db"
        with self.assertRaises(ValueError):
            security.restore(backup, dest, password + "no")
        security.restore(backup, dest, password)
        other = Store(dest)
        self.addCleanup(other.db.close)
        self.assertFalse(other.call("devices")[0]["enabled"])
        self.assertEqual(other.asset("B1")["site"], "A")
        with self.assertRaises(PermissionError):
            security.identify(other, res["token"])
        security.logout(self.s, res["token"])
        with self.assertRaises(PermissionError):
            security.identify(self.s, res["token"])

    def test_encrypted_forward(self):
        cert = self.path / "test.crt"
        key = self.path / "server.key"
        subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-keyout",
                str(key),
                "-out",
                str(cert),
                "-days",
                "1",
                "-subj",
                "/CN=localhost",
                "-addext",
                "subjectAltName=DNS:localhost",
            ],
            check=True,
            capture_output=True,
        )
        disk = self.path / "buffer"
        buffer = edge.Spool(disk)
        buffer.put("sensor", self.t, 1, self.packet["reading"])
        buffer.db.close()
        buffer = edge.Spool(disk)
        self.addCleanup(buffer.db.close)
        ctx = ssl.create_default_context(cafile=str(cert))
        with running(server(self.s, 0, cert=cert, key=key)) as port:
            url = f"https://localhost:{port}/edge"
            with self.assertRaises(RuntimeError):
                buffer.send("sensor", "00" * 32, url, ctx)
            self.assertEqual(buffer.send("sensor", self.secret, url, ctx), {"sent": 1})
            self.assertEqual(buffer.send("sensor", self.secret, url, ctx), {"sent": 0})
            self.assertEqual(len(self.s.recent("B1")), 1)
            from lab.fleet import network

            key = network.enroll(self.s, "A")["secret"]
            endpoint = f"https://localhost:{port}/sites"
            for _ in range(3):
                with self.assertRaises(ValueError):
                    network.publish(self.s, "A", endpoint, "00" * 32, cert)
            self.assertEqual(
                network.publish(self.s, "A", endpoint, key, cert)["accepted"], "A"
            )
            report = self.s.call("network")
            self.assertTrue(
                any(
                    e["action"] == "blocked-site" and e["review"]
                    for e in report["events"]
                )
            )
            self.assertEqual(report["peers"][0]["site"], "A")

    def test_operator(self):
        secret = security.enroll(self.s, "jules", "viewer", "operator passphrase")
        with running(server(self.s, 0)) as port:

            def post(op, p=None, token=""):
                conn = http.client.HTTPConnection("127.0.0.1", port)
                conn.request(
                    "POST",
                    "/fleet/api",
                    dump(dict(op=op, params=p or {})),
                    headers={
                        "X-Fleet": "1",
                        "Content-Type": "application/json",
                        "Authorization": "Bearer " + token,
                    },
                )
                r = conn.getresponse()
                return r.status, json.loads(r.read())

            self.assertEqual(post("fleet")[0], 403)
            with patch("lab.fleet.security.time.time", return_value=self.t):
                status, auth = post(
                    "login",
                    dict(
                        user="jules",
                        password="operator passphrase",
                        otp=pyotp.TOTP(secret).at(self.t),
                    ),
                )
            self.assertEqual(status, 200)
            self.assertEqual(post("fleet", token=auth["token"])[0], 200)
            self.assertEqual(post("approve", token=auth["token"])[0], 403)
            self.assertEqual(post("logout", token=auth["token"])[0], 200)
            self.assertEqual(post("fleet", token=auth["token"])[0], 403)
            conn = http.client.HTTPConnection("127.0.0.1", port)
            conn.request("GET", "/fleet/tag?id=B1")
            self.assertIn(b"<svg", conn.getresponse().read())
