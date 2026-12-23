import json
import os
import threading
import time
import unittest
from http.client import HTTPConnection
from unittest.mock import patch

from lab.fleet.http import server
from lab.fleet.store import Store


class OEM(unittest.TestCase):
    def test_api(self):
        with patch.dict(os.environ, NT_TENANT="east"):
            s = Store()
            self.addCleanup(s.db.close)
            for k in ("A", "B", "C"):
                s.call(
                    "register", dict(id=k, name="private", site="M", family="motors")
                )
            t = int(time.time()) + 1800
            terms = dict(plan="Pilot", assets=3, reference="contract", expires=t)
            s.call("agreement", terms)
            grant = dict(
                client="OEM",
                site="M",
                assets=[dict(asset=k, external="ID" + k) for k in ("A", "C")],
                expires=t,
            )
            with self.assertRaises(ValueError):
                s.call("oem_grant", dict(grant, site="wrong"))
            token = s.call("oem_grant", grant)["token"]
            self.assertNotIn(token, str(s.many("SELECT * FROM partners")))
            server1 = server(s, 0)
            self.addCleanup(server1.server_close)
            threading.Thread(target=server1.serve_forever, daemon=True).start()
            self.addCleanup(server1.shutdown)

            def fetch(tok, q=""):
                conn = HTTPConnection("127.0.0.1", server1.server_port, timeout=4)
                try:
                    conn.request(
                        "GET",
                        "/fleet/oem/v1/equipment" + q,
                        headers={"Authorization": "Bearer " + tok},
                    )
                    r = conn.getresponse()
                    return r.status, json.loads(r.read())
                finally:
                    conn.close()

            self.assertEqual(fetch("invalid")[0], 403)
            self.assertEqual(fetch(token, "?limit=500")[0], 400)
            page = fetch(token, "?limit=1")[1]
            self.assertEqual(page["next"], "IDA")
            self.assertEqual(
                fetch(token, "?after=IDA")[1]["equipment"][0]["equipment"], "IDC"
            )
            self.assertNotIn("IDB", str(fetch(token)))
            self.assertNotIn("private", str(page))
            fresh = s.call("oem_grant", grant)["token"]
            self.assertEqual(fetch(token)[0], 403)
            self.assertEqual(fetch(fresh)[0], 200)
            s.call("oem_revoke", dict(client="OEM"))
            self.assertEqual(fetch(fresh)[0], 403)
            tok = s.call("oem_grant", grant)["token"]
            s.call("agreement", dict(terms, plan="Cancelled"))
            self.assertEqual(fetch(tok)[0], 403)
