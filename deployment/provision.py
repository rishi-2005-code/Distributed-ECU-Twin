"""Run once inside the isolated Compose network. Hand out bucket-scoped credentials."""

import json
import os
import time
from pathlib import Path
from urllib.request import Request, urlopen


def request(resource, body=None):
    req = Request(
        "http://influx:8086/api/v2/" + resource,
        data=json.dumps(body).encode() if body else None,
        headers={
            "Authorization": "Token " + os.environ["INFLUX_TOKEN"],
            "Content-Type": "application/json",
        },
    )
    with urlopen(req, timeout=4) as response:
        return json.load(response)


def main():
    for _ in range(45):
        try:
            bucket = request("buckets?name=lab&org=ecu")["buckets"][0]
            break
        except (OSError, IndexError):
            time.sleep(2)
    else:
        raise SystemExit("Lab bucket unavailable")
    for scope, uid in [("read", 472), ("write", 10001)]:
        folder = Path("/") / scope
        path = folder / "token"
        if path.exists() and (folder / "bucket").read_text() == bucket["id"]:
            continue
        authorization = request(
            "authorizations",
            {
                "orgID": bucket["orgID"],
                "description": "NeuroTwin Industrial Intelligence " + scope,
                "permissions": [
                    {
                        "action": scope,
                        "resource": {
                            "type": "buckets",
                            "id": bucket["id"],
                            "orgID": bucket["orgID"],
                        },
                    }
                ],
            },
        )
        temp = folder / "new"
        temp.write_text(authorization["token"])
        temp.chmod(0o400)
        os.chown(temp, uid, 0)
        temp.replace(path)
        (folder / "bucket").write_text(bucket["id"])


if __name__ == "__main__":
    main()
