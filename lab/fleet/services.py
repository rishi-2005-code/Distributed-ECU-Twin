"""Human-reviewed maintenance exchange, grounded retrieval, and pilot evidence."""

import json
import os
import re
import time
from datetime import datetime, timezone
from http.client import HTTPSConnection
from urllib.parse import urlsplit

from sklearn.feature_extraction.text import TfidfVectorizer

from ..assistant import cards, summarize
from ..data import ROOT
from .analysis import number
from .store import code, dump, note

PROVIDERS = ("maximo", "sap", "dynamics", "oracle", "erpnext")


def mapping(provider, asset, job):
    title = f"NeuroTwin-{job['id']} {asset['id']} {job['cause']}"
    start = datetime.fromtimestamp(job["scheduled"], timezone.utc).isoformat()
    end = datetime.fromtimestamp(job["end"], timezone.utc).isoformat()
    key = asset["id"]
    return {
        "maximo": dict(
            siteid=asset["site"],
            assetnum=key,
            description=title,
            targstartdate=start,
            targcompdate=end,
        ),
        "sap": dict(
            Equipment=key,
            MaintenanceNotificationDesc=title[:40],
            MaintNotifLongText=job["inspection"],
        ),
        "dynamics": dict(
            msdyn_name=title,
            msdyn_workordersummary=job["inspection"],
            msdyn_timefrompromised=start,
            msdyn_timetopromised=end,
        ),
        "oracle": dict(
            OrganizationCode=asset["site"],
            WorkOrderDescription=title,
            PlannedStartDate=start,
            PlannedCompletionDate=end,
            assets=[dict(AssetNumber=key)],
        ),
        "erpnext": dict(
            asset=key,
            description=title,
            repair_status="Pending",
            failure_date=datetime.fromtimestamp(job["created"], timezone.utc)
            .date()
            .isoformat(),
        ),
    }[provider]


def dispatch_order(s, item, url, headers, fields, actor, transport=None):
    """Explicit CLI only. Failed/ambiguous requests require reconciliation before retry."""
    endpoint = urlsplit(url)
    if (
        s.demo
        or endpoint.scheme != "https"
        or endpoint.username
        or endpoint.password
        or not endpoint.hostname
        or endpoint.fragment
    ):
        raise ValueError("Use a site database and configured HTTPS receiver")
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        row = s.one(
            "SELECT o.*,j.state AS job_state FROM outgoing o JOIN jobs j ON o.job=j.id WHERE o.id=? AND o.state='Queued'",
            (item,),
        )
        if row["job_state"] != "Scheduled":
            raise ValueError("Work order no longer scheduled")
        data = json.loads(row["payload"])
        body = dump({**data["payload"], **fields})
        s.sql("UPDATE outgoing SET state='Unconfirmed' WHERE id=?", (item,))
        s.log(actor, "dispatch", data["asset"], dict(id=item, host=endpoint.hostname))
    conn = (transport or HTTPSConnection)(
        endpoint.hostname, endpoint.port or 443, timeout=12
    )
    try:
        conn.request(
            "POST",
            (endpoint.path or "/") + ("?" + endpoint.query if endpoint.query else ""),
            body,
            {
                **headers,
                "Content-Type": "application/json",
                "Idempotency-Key": data["key"],
            },
        )
        resp = conn.getresponse()
        if not 200 <= resp.status < 300:
            raise RuntimeError("ERP response requires reconciliation")
        reference = resp.getheader("Location") or resp.getheader("OData-EntityId")
        if not reference:
            obj = json.loads(resp.read(1048576) or b"{}")
            values = obj.get("data", obj.get("d", obj))
            reference = next(
                (
                    str(values[k])
                    for k in (
                        "wonum",
                        "MaintenanceNotification",
                        "WorkOrderNumber",
                        "msdyn_workorderid",
                        "name",
                        "id",
                    )
                    if values.get(k)
                ),
                None,
            )
        if not reference:
            raise RuntimeError("Check external order ID manually")
        return s.call("reconcile", dict(id=item, reference=reference[:180]), actor)
    finally:
        conn.close()


def ask(s, p):
    q = note(p["question"], 500)
    key = p.get("asset")
    data = s.fleet()
    assets = data["assets"]
    selected = [a for a in assets if a["id"] == key] if key else assets
    if not selected:
        raise ValueError("Select a registered asset")
    critical = sorted(
        [
            a
            for a in assets
            if not a["stale"]
            and a["condition"]["state"] in ("Inspect", "Urgent", "Check sensor")
        ],
        key=lambda a: (
            a["condition"]["score"] or 0,
            -a.get("criticality", 1),
            -(a["exposure"] or 0),
        ),
    )
    jobs = [j for j in data["jobs"] if not key or j["asset"] == key]
    a = selected[0] if key else (critical or assets)[0]
    snippets = cards().copy()
    # Only use reviewed drawing extracts. Preserve the sheet and its source digest.
    from ..pilot.ledger import records

    for proof in records(s, a["id"]):
        if proof["kind"] == "diagram" and proof["status"] == "Accepted":
            body = proof["body"]
            snippets.append(
                dict(
                    id="G" + str(proof["id"]),
                    title="Drawing " + body["reference"] + " · " + proof["digest"][:12],
                    text=body["summary"][:600],
                )
            )
    for doc in s.many("SELECT * FROM manuals WHERE asset=? OR asset='ALL'", (a["id"],)):
        for i, chunk in enumerate(re.split(r"\n\n+", doc["body"])[:150]):
            snippets.append(
                dict(
                    id=f"D{len(snippets)}",
                    title=doc["title"] + " · " + doc["id"] + " / " + str(i + 1),
                    text=chunk[:600],
                )
            )
    for j in jobs:
        if j["asset"] == a["id"] and j.get("inspection"):
            snippets.append(
                dict(
                    id="W" + str(j["id"]),
                    title=j["cause"],
                    text=j["inspection"] + " " + j.get("repair", ""),
                )
            )
    passport = s.summary(a["id"], True)
    recent = passport["observations"][-6:]
    sensor_issue = a["condition"]["state"] == "Check sensor"
    # Use only the consecutive unflagged tail. Never span a known bad reading.
    for idx in range(len(recent) - 1, -1, -1):
        if recent[idx]["x"].get("flags"):
            recent = recent[idx + 1 :]
            break
    evidence_text = "Insufficient reliable observations for a trend."
    if len(recent) >= 2 and not a["stale"] and not sensor_issue:
        first = recent[0]["x"]
        last = recent[-1]["x"]
        evidence_text = (
            f"Vibration moved from {first['vibration_mg']:.2f} to {last['vibration_mg']:.2f} mg. "
            f"Case temperature moved from {first['temp_c']:.1f} to {last['temp_c']:.1f} °C. "
            f"Input power moved from {first['kw']:.3f} to {last['kw']:.3f} kW."
        )
        snippets.append(
            dict(id="T1", title="Sensor trend · " + a["id"], text=evidence_text)
        )
    for r in passport["evidence"][:4]:
        m = r["metrics"]
        snippets.append(
            dict(
                id="E" + str(r["t"]) + r["kind"],
                title=r["kind"] + " inspection",
                text=m["label"]
                + (". Review indicated." if m["review"] else ". No change flagged."),
            )
        )
    verified = [
        j
        for j in data["jobs"]
        if j.get("verification", {}).get("passed")
        and j.get("repair")
        and j["asset"] != a["id"]
        and any(b["id"] == j["asset"] and b["family"] == a["family"] for b in assets)
    ]
    for j in verified[:20]:
        snippets.append(
            dict(
                id="P" + str(j["id"]),
                title="Verified peer repair · " + j["asset"],
                text=j["cause"] + " — " + j["repair"][:350],
            )
        )
    causes = a["condition"]["causes"]
    current = causes[0]["note"] if causes and not a["stale"] else None
    vec = TfidfVectorizer(stop_words="english")
    m = vec.fit_transform([x["title"] + " " + x["text"] for x in snippets])
    scores = (vec.transform([q]) @ m.T).toarray()[0]
    refs = [snippets[i] for i in scores.argsort()[::-1] if scores[i] > 0.015]
    if current:
        refs = [x for x in snippets if x["id"] == current] + [
            x for x in refs if x["id"] != current
        ]
    if re.search(r"energy|consum|waste|kwh|carbon|bill", q, re.I):
        cost = [a["energy"]["rupees"] for a in selected]
        answer = f"Recorded intervals in each asset’s latest 30-day window total {sum(z['energy']['kwh'] for z in selected):,.2f} kWh. "
        answer += (
            f"Estimated cost ₹{sum(cost):,.2f}."
            if None not in cost
            else "Missing tariff data."
        )
    elif re.search("repeat|history|repair|bearing|work order", q, re.I):
        picked = [j for j in jobs if "bearing" not in q.lower() or j["part"] == "BRG"]
        answer = "Matching work orders — " + (
            ", ".join(f"#{j['id']} {j['asset']} ({j['status']})" for j in picked[:10])
            or "none"
        )
    elif re.search("which|priorit|top|five|inspect", q, re.I):
        missing = [a["id"] for a in assets if a["stale"]]
        answer = "Review queue — " + (
            ", ".join(
                t["id"] + " (" + t["condition"]["state"] + ")" for t in critical[:5]
            )
            or "no active flags"
        )
        if missing:
            answer += ". Offline — " + ", ".join(missing[:10])
    elif a["stale"] or not a["reading"]:
        answer = "No current telemetry. Check the measurement source."
    else:
        answer = (
            a["id"]
            + " · "
            + a["condition"]["state"]
            + ". "
            + ("Possible " + causes[0]["label"].lower() + ". " if causes else "")
            + f"Latest {a['reading']['kw']:.3f} kW and {a['reading']['temp_c']:.1f} °C."
        )
    result = dict(
        answer=answer,
        references=refs[:3],
        question=q,
        evidence=dict(
            asset=a["id"],
            source="synthetic" if s.demo else "site",
            time=a["last"],
            advisory=None,
            faults=[],
            state=a["condition"]["state"],
            stale=a["stale"],
        ),
    )
    explain = re.search(r"why|evidence|explain|trend|similar|peer", q, re.I)
    candidates = None
    if explain and a["reading"] and not a["stale"] and sensor_issue:
        issue = a["condition"].get("fault") or "Sensor quality check failed"
        result["answer"] = (
            f"{a['id']} · {issue}. Verify the measurement source before interpreting a trend."
        )
        result["evidence"]["sensor_issue"] = issue
        candidates = [r for r in result["references"] if r["id"] == current]
    elif explain and a["reading"] and not a["stale"]:
        top = causes[0]["label"] if causes else "No ranked cause"
        matched = [j for j in verified if j["cause"] == top]
        extra = [
            c
            for c in snippets
            if c["id"] == "T1"
            or c["id"].startswith("E")
            or (matched and c["id"] == "P" + str(matched[0]["id"]))
        ]
        result["references"] = list({c["id"]: c for c in [*refs[:2], *extra]}.values())
        result["answer"] = (
            f"{a['id']} · {top}. "
            + evidence_text
            + f" Found {len(matched)} verified peer {'repair' if len(matched) == 1 else 'repairs'} for this cause. Compare loads and check the inspection evidence."
        )
        if re.search(r"similar|peer", q, re.I):
            chosen = {"P" + str(j["id"]) for j in matched}
            candidates = [r for r in extra if r["id"] in chosen]
        elif re.search(r"trend", q, re.I):
            candidates = [r for r in extra if r["id"] == "T1"]
        result["evidence"].update(
            reading=a["reading"],
            basis=a["risk_basis"],
            recent_job_ids=[j["id"] for j in jobs if j["asset"] == a["id"]][:5],
        )
    if candidates is None:
        candidates = result["references"]
    if os.getenv("FLEET_OLLAMA") and not a["stale"] and a["reading"] and candidates:
        # Narrow the language model input. Keep every reference visible to the user.
        try:
            summary = summarize(
                dict(result, references=candidates), os.environ["FLEET_OLLAMA"]
            )
            result = dict(summary, references=result["references"])
        except (ValueError, OSError, RuntimeError, KeyError):
            result["warning"] = "Local model unavailable. Showing retrieved records."
    return result


def pilot(s, p, end=None):
    # Explicit site adjudication. No inference about unseen failures from an empty log.
    a = s.fleet()
    jobs = [j for j in a["jobs"] if j["source"] != "watchdog"]
    n = len(a["assets"])
    span = number(p.get("days", 30), 1, 366)
    end = int(time.time()) if end is None else end
    start = end - span * 86400
    missed = p.get("missed")
    if missed is not None and (type(missed) is not int or missed < 0):
        raise ValueError("Supply verified missed episodes")
    episodes = [j for j in jobs if start <= j["created"] <= end]
    reviewed = [j for j in episodes if "confirmed" in j or j.get("fault_confirmed")]
    hits = sum(j.get("fault_confirmed") or j["confirmed"] for j in reviewed)
    total = 0
    tracked = 0
    for asset in a["assets"]:
        cadence = asset.get("expected_seconds")
        if not cadence:
            continue
        intervals = {
            int((r["t"] - start - 1) // cadence)
            for r in s.sql(
                "SELECT t FROM samples WHERE asset=? AND t>? AND t<=? AND json_extract(point,'$.flags')=0",
                (asset["id"], start, end),
            )
        }
        total += min(1, len(intervals) * cadence / (span * 86400))
        tracked += 1
    benefit = p.get("verified_benefit_inr")
    cost = p.get("total_cost_inr")
    return dict(
        assets=n,
        window_days=span,
        valid_coverage_pct=round(100 * total / tracked, 3) if tracked else None,
        assets_with_cadence=tracked,
        reviewed=len(reviewed),
        confirmed=hits,
        unreviewed=len(episodes) - len(reviewed),
        recovered=sum(j["status"] == "Closed" for j in episodes),
        repeat_checks=sum(
            h["action"] == "verify" and h["status"] == "Review"
            for j in episodes
            for h in j["history"]
        ),
        false_per_asset_month=round((len(reviewed) - hits) * 30 / n / span, 4)
        if n and reviewed
        else None,
        recall=round(hits / (hits + missed), 4)
        if missed is not None and hits + missed
        else None,
        roi_pct=round(100 * (number(benefit) / number(cost, 0.01) - 1), 2)
        if cost is not None and benefit is not None
        else None,
        synthetic=s.demo,
        model_study=json.loads((ROOT / "reports/fleet-models.json").read_text())
        if s.demo
        else None,
    )


def service(s, op, p, actor):
    if op == "ask":
        return ask(s, p)
    if op == "manual":
        if p["asset"] != "ALL":
            s.asset(p["asset"])
        s.sql(
            "INSERT INTO manuals VALUES(?,?,?,?)",
            (code(p["id"]), p["asset"], note(p["title"]), note(p["text"], 60000)),
        )
        return {"stored": p["id"]}
    if op == "pilot":
        return pilot(s, p)
    if op == "enqueue":
        j = s.job(p["asset"], p["job"])
        if j["status"] != "Scheduled" or p["provider"] not in PROVIDERS:
            raise ValueError("Select a scheduled job and supported adapter")
        a = s.asset(p["asset"])
        obj = dict(
            provider=p["provider"],
            asset=a["id"],
            key=f"ecu-{a['site']}-{a['id']}-{j['id']}",
            payload=mapping(p["provider"], a, j),
        )
        r = s.sql(
            "INSERT INTO outgoing(job,provider,payload,state) VALUES(?,?,?,'Queued')",
            (j["id"], p["provider"], dump(obj)),
        )
        return dict(id=r.lastrowid, **obj)
    if op == "queue":
        return s.many("SELECT * FROM outgoing ORDER BY id DESC")
    if op == "reconcile":
        ref = note(p["reference"])
        state = "Queued" if ref == "CONFIRMED_ABSENT" else "Delivered"
        if not s.sql(
            "UPDATE outgoing SET state=?,reference=? WHERE id=? AND state='Unconfirmed'",
            (state, ref, p["id"]),
        ).rowcount:
            raise ValueError("No pending receipt")
        return dict(reference=ref, state=state)
    if op == "devices":
        return s.many(
            "SELECT d.id,d.asset,d.last,d.online,d.version,d.enabled,r.version target,r.state FROM devices d LEFT JOIN releases r ON r.device=d.id"
        )
    if op == "disable":
        if not s.sql(
            "UPDATE devices SET enabled=0 WHERE id=?", (p["device"],)
        ).rowcount:
            raise ValueError("Unknown device")
        return {"disabled": True}
    if op == "recover" and s.demo:
        key = p["asset"]
        job = s.job(key, p["job"])
        if job["status"] != "Verify":
            raise ValueError("Complete the repair first")
        first = s.recent(key, 120)[0]["x"].copy()
        first.pop("rise_c")
        first["seconds"] = 1
        first["hours"] = s.recent(key, 1)[0]["x"].get(
            "hours", job["before"].get("hours", 0)
        )
        t = max(int(time.time()), s.recent(key, 1)[0]["t"])
        for i in range(3):
            first["hours"] += 1 / 3600
            s.add(key, t + i + 1, first, "synthetic recovery")
        return {"samples": 3}
    raise ValueError("Unknown operation")
