"""Feed a synthetic serial stream through the complete gateway stack on POSIX."""

import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import unittest

import httpx

from lab.bridge import HOST
from lab.data import ROOT


def local_ports():
    with socket.socket() as first, socket.socket() as second, socket.socket() as third:
        sockets = (first, second, third)
        for s in sockets:
            s.bind((HOST, 0))
        return [str(s.getsockname()[1]) for s in sockets]


@unittest.skipUnless(hasattr(os, "openpty"), "Requires a POSIX pseudo-terminal")
class Gateway(unittest.TestCase):
    def test_end_to_end_stale_usb(self):
        api, modbus, opc = local_ports()
        token = secrets.token_urlsafe(32)
        rows = subprocess.check_output(
            [str(ROOT / "build/sim"), "healthy", "42", "15"]
        ).splitlines(keepends=True)[1:]
        master, slave = os.openpty()
        self.addCleanup(os.close, slave)
        self.addCleanup(os.close, master)
        stop = threading.Event()

        def stream():
            for line in rows:
                if stop.is_set():
                    return
                os.write(master, line)
                time.sleep(0.01)

        url = f"http://{HOST}:{api}/v1/sample"
        with subprocess.Popen(
            [
                sys.executable,
                "-m",
                "lab",
                "bridge",
                "--device",
                os.ttyname(slave),
                "--port",
                api,
                "--modbus",
                modbus,
                "--opc",
                opc,
            ],
            cwd=ROOT,
            env={**os.environ, "ECU_API_TOKEN": token},
        ) as process:
            try:
                with httpx.Client(trust_env=False, timeout=2) as client:
                    for _ in range(300):
                        try:
                            self.assertEqual(client.get(url).status_code, 401)
                            break
                        except httpx.ConnectError:
                            self.assertIsNone(process.poll())
                            time.sleep(0.1)
                    else:
                        self.fail("Bridge startup timeout")
                    client.headers["Authorization"] = "Bearer " + token
                    self.assertEqual(client.get(url).status_code, 503)
                    writer = threading.Thread(target=stream, daemon=True)
                    writer.start()
                    try:
                        for _ in range(80):
                            time.sleep(0.1)
                            response = client.get(url)
                            if (
                                response.status_code == 200
                                and response.json()["state"] == 1
                            ):
                                self.assertEqual(response.json()["source"], "usb")
                                break
                        else:
                            self.fail("No running sample received")
                    finally:
                        stop.set()
                        writer.join(timeout=1)
                    for _ in range(35):
                        if client.get(url).status_code == 503:
                            break
                        time.sleep(0.1)
                    else:
                        self.fail("Silent serial stream returned old data")
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=10)
                    except subprocess.TimeoutExpired:
                        process.kill()
