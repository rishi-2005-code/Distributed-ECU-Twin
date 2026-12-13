"""Condition landmarks, cross-load safeguards and communication supervision."""

import json
import time

import numpy as np

from . import analysis as ai


def landmark(s, h):
    if "condition" not in h and "at_hours" not in h:
        return
    at = ai.number(h["at_hours"])
    if at >= h["hours"] or h["condition"] not in ("Normal", "Inspect", "Urgent"):
        raise ValueError("Record condition at a known landmark before exit")
    s.sql("INSERT INTO landmarks VALUES(?,?,?)", (h["id"], at, h["condition"]))


def prognosis(s, family, age, state):
    """Match a single prior landmark per history. Fall back to unconditional peers."""
    if age is None:
        return [], "unavailable"
    if state in ("Normal", "Inspect", "Urgent"):
        group = list(
            s.sql(
                """SELECT h.hours,h.failed FROM histories h JOIN landmarks l
            ON h.id=l.id WHERE h.family=? AND l.condition=? AND l.at_hours BETWEEN ? AND ?
            AND h.hours>?""",
                (family, state, age - 250, age, age),
            )
        )
        if len(group) >= 10:
            return group, "condition + family + age"
    return list(
        s.sql(
            "SELECT h.hours,h.failed FROM histories h LEFT JOIN landmarks l ON l.id=h.id WHERE h.family=? AND l.id IS NULL AND h.hours>?",
            (family, age),
        )
    ), "family + age only"


def transfer(s, key, x, band):
    """Screen for large persistent changes outside an approved operating point.
    The transfer can raise a review, never certify a healthy machine.
    """
    if band == "idle":
        return None
    options = []
    for r in s.sql(
        "SELECT id,band,model FROM models WHERE asset=? AND state='active' AND band!='idle'",
        (key,),
    ):
        a, b = r["band"].split("/"), band.split("/")
        if len(a) != 4 or any((u == "?") != (v == "?") for u, v in zip(a, b)):
            continue
        steps = [abs(int(u) - int(v)) if u != "?" else 0 for u, v in zip(a, b)]
        if any(d > limit for d, limit in zip(steps, (2, 4, 2, 2))):
            continue
        options.append((sum(steps), r["id"], r))
    if not options:
        return None
    distance, version, r = min(options)
    m = json.loads(r["model"])
    m["mode"] = band
    # Avoid interpreting a normal change in torque as a mechanical fault.
    previous = r["band"].split("/")[1]
    ratio = (
        1.0
        if previous == "?"
        else max(0.5, min(2, x["load_pct"] / max(10, int(previous) * 10)))
    )
    mu = np.array(m["mean"])
    mu[2:] *= ratio
    floor = np.maximum(np.abs(mu) * [0.10, 0.08, 0.15, 0.15], [1.0, 2.0, 0.01, 0.001])
    m["variance"] = np.maximum(
        m["variance"], (floor * (1 + 0.25 * distance)) ** 2
    ).tolist()
    m["mean"] = mu.tolist()
    result = ai.diagnosis(x, m)
    if result["state"] in ("Urgent", "Inspect"):
        result.update(transfer_from=r["band"], version=version, mode=band)
        return result
    return None


def drift(rows, baseline):
    if not baseline:
        return None
    samples = [
        r["x"]
        for r in rows
        if r["result"].get("version") == baseline["version"]
        and not r["result"].get("transfer_from")
        and not r["x"]["flags"]
    ][-24:]
    if len(samples) < 12:
        return None
    mu = np.array(baseline["mean"])
    spread = np.maximum(
        np.sqrt(baseline["variance"]),
        np.maximum(np.abs(mu) * [0.07, 0, 0.06, 0.06], [0.8, 1.5, 0.003, 0.00002]),
    )
    z = (np.array([[x[c] for c in ai.CHANNELS] for x in samples]) - mu) / spread
    shift = np.median(z, axis=0)
    return dict(
        samples=len(samples),
        median_shift=dict(zip(ai.CHANNELS, shift.round(3).tolist())),
        review=[k for k, d in zip(ai.CHANNELS, shift) if abs(d) >= 1.5],
    )


def watch(s, now=None):
    """Run periodically even without an open browser or incoming telemetry."""
    if s.demo:
        return 0
    now = int(time.time()) if now is None else now
    opened = 0
    for row in s.sql("""SELECT id,meta,(SELECT MAX(t) FROM samples WHERE samples.asset=assets.id) AS last
        FROM assets WHERE json_extract(meta,'$.expected_seconds') IS NOT NULL"""):
        a = json.loads(row["meta"])
        last = row["last"] or a.get("registered")
        if last is None or now - last <= 3 * a["expected_seconds"]:
            continue
        key = row["id"]
        body = dict(
            created=now,
            source="watchdog",
            state="Offline",
            part="LINK",
            cause="Communication loss",
            note="M04",
            before={},
            history=[],
            last_seen=row["last"],
            needs_part=False,
        )
        if s.open_job(key, body):
            s.log("watchdog", "link-lost", key, dict(last=row["last"]))
            opened += 1
    return opened


def restore_link(s, key, t, expected):
    if s.demo or not expected or time.time() - t > 3 * expected:
        return
    rows = s.many(
        "SELECT id,body FROM jobs WHERE asset=? AND state='Review' AND json_extract(body,'$.source')='watchdog'",
        (key,),
    )
    for row in rows:
        j = json.loads(row["body"])
        recent = s.recent(key, 3)
        if (
            len(recent) < 3
            or recent[0]["t"] < j["created"]
            or any(b["t"] - a["t"] > 3 * expected for a, b in zip(recent, recent[1:]))
        ):
            continue
        j["history"].append(
            dict(action="link restored", by="watchdog", t=t, status="Closed")
        )
        s.sql(
            "UPDATE jobs SET state='Closed', body=? WHERE id=?",
            (json.dumps(j), row["id"]),
        )
        s.log("watchdog", "link-restored", key, dict(job=row["id"]))
