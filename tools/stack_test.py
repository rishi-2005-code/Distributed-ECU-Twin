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


def has_samples(result):
    """An initialized Grafana frame may have no columns before the first write."""
    if result.get("error"):
        return False
    for frame in result.get("frames") or []:
        columns = frame.get("data", {}).get("values") or []
        if len(columns) < 2 or not columns[0]:
            continue
        for series in columns[1:]:
            if (
                series
                and len(series) == len(columns[0])
                and any(
                    ts is not None and value is not None
                    for ts, value in zip(columns[0], series, strict=True)
                )
            ):
                return True
    return False


def check_panels():
    panels = request("dashboards/uid/ecu-lab")["dashboard"]["panels"]
    if len(panels) != 6 or any(not p.get("targets") for p in panels):
        return False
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
    now = int(time.time() * 1000)
    results = request(
        "ds/query", {"queries": queries, "from": str(now - 120000), "to": str(now)}
    )["results"]
    expected = {q["refId"] for q in queries}
    return (
        len(expected) == 6
        and set(results) == expected
        and all(has_samples(result) for result in results.values())
    )


def main():
    for attempt in range(50):
        try:
            if check_panels():
                print("All six Grafana panels returned observations.")
                return
            print("Waiting for six populated Grafana panels.", flush=True)
        except (OSError, KeyError, ValueError) as exc:
            print(type(exc).__name__, flush=True)
        if attempt < 49:
            time.sleep(3)
    raise SystemExit("No complete end-to-end dashboard response")


if __name__ == "__main__":
    main()
