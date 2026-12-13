"""Check dashboard provisioning and query through the actual Grafana data source."""

import base64
import json
import os
import time
import urllib.request


def request(path, body=None):
    creds = base64.b64encode(
        ("admin:" + os.environ["GRAFANA_PASSWORD"]).encode()
    ).decode()
    req = urllib.request.Request(
        "http://127.0.0.1:3300/api/" + path,
        data=json.dumps(body).encode() if body else None,
        headers={"Authorization": "Basic " + creds, "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=6) as resp:
        return json.load(resp)


for _ in range(50):
    try:
        panels = request("dashboards/uid/ecu-lab")["dashboard"]["panels"]
        assert len(panels) == 6
        queries = [
            {
                **p["targets"][0],
                "refId": str(p["id"]),
                "datasource": p["datasource"],
                "intervalMs": 1000,
                "maxDataPoints": 300,
            }
            for p in panels
        ]
        result = request(
            "ds/query",
            {
                "queries": queries,
                "from": str(int(time.time() * 1000) - 120000),
                "to": str(int(time.time() * 1000)),
            },
        )
        assert len(result["results"]) == 6 and all(
            any(f["data"]["values"][0] for f in v["frames"])
            for v in result["results"].values()
        )
        print("All six Grafana panels returned observations.")
        break
    except (OSError, KeyError, AssertionError, ValueError) as exc:
        print(type(exc).__name__, flush=True)
        time.sleep(3)
else:
    raise SystemExit("No complete end-to-end dashboard response")
