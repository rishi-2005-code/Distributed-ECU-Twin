"""Printable, self-contained engineering snapshots with no third-party resources."""

import os
import time
from datetime import datetime, timezone
from html import escape
from pathlib import Path

from .operations import overview


def stamp(t):
    return (
        datetime.fromtimestamp(t, timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        if t
        else "No reading"
    )


def table(headers, rows):
    def cell(x):
        return "—" if x is None else escape(str(x))

    def row(values, tag):
        return "<tr>" + "".join(f"<{tag}>{cell(v)}</{tag}>" for v in values) + "</tr>"

    body = "".join(row(values, "td") for values in rows)
    if not body:
        return "<p>No records in this selection.</p>"
    return (
        "<table><thead>"
        + row(headers, "th")
        + "</thead><tbody>"
        + body
        + "</tbody></table>"
    )


def pct(x):
    return None if x is None else f"{100 * x:.1f}%"


def document(s, site=""):
    now = int(time.time())
    data = s.fleet()
    ops = overview(s, site)
    assets = {a["id"]: a for a in data["assets"] if not site or a["site"] == site}
    if site and not assets:
        raise ValueError("Unknown site")
    jobs = [j for j in data["jobs"] if j["asset"] in assets]
    alerts = [
        (
            key,
            "Offline" if a["stale"] else a["condition"]["state"],
            stamp(a["last"]),
            a["risk_basis"],
            pct(a["risk"]["720"]),
            a["exposure"],
        )
        for key, a in assets.items()
    ]
    jobs.sort(key=lambda j: j["status"] in ("Dismissed", "Closed"))
    head = s.audit()["head"]
    title = "Training fleet · synthetic" if s.demo else "Site records"
    kwh = sum(a["energy"]["kwh"] for a in assets.values())
    html = f"""<!doctype html><html lang="en"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <title>ECU engineering review</title>
    <style>body{{max-width:1060px;margin:30px auto;padding:0 18px;color:#143049;font:15px/1.55 system-ui}}
    h1,h2{{line-height:1.2}}h2{{margin-top:32px;color:#007569;break-after:avoid}}
    header{{border-top:6px solid #007569;padding-top:20px}}p,code{{overflow-wrap:anywhere}}
    table{{width:100%;border-collapse:collapse;font-size:13px}}td,th{{border-bottom:1px solid #dae4eb;text-align:left;padding:7px;overflow-wrap:anywhere}}th{{background:#e8f5f2}}
    tr{{break-inside:avoid}}@media print{{body{{font-size:10pt}}td,th{{font-size:9pt}}}}</style>
    <header>{title} · {stamp(now)}</header><h1>Engineering review · {escape(site or "All local sites")}</h1>
    <p>{len(assets)} machines · {sum(j["status"] not in ("Closed", "Dismissed") for j in jobs)} open findings · {kwh:,.2f} kWh recorded</p>
    <h2>Condition and 720-hour outlook</h2>
    {table(["Asset", "Condition", "Latest", "Risk basis", "Risk", "Exposure ₹"], alerts)}
    <p>Operating hours. Missing forecasts mean there was insufficient evidence or no valid reading. Exposure uses estimated outage costs.</p>
    <h2>Maintenance and inspections</h2>
    {table(["Order", "Asset", "Finding", "Status", "Assignee", "Planned start", "Cost ₹"], [(j["id"], j["asset"], j["cause"], j["status"], j.get("tech"), stamp(j["scheduled"]) if j.get("scheduled") else None, j.get("cost")) for j in jobs])}
    <h2>Energy and emissions</h2>
    {table(["Asset", "Observed h", "Excluded h", "kWh", "Cost ₹", "Estimated kg CO₂e"], [(a["id"], *[a["energy"][k] for k in ("duration_h", "invalid_h", "kwh", "rupees", "kg_co2e")]) for a in assets.values()])}
    <p>Per-machine windows end at the last reading and cover up to 30 days. Missing intervals are excluded.</p>
    <h2>Production shifts</h2>
    {table(["Site", "Line", "End", "Availability", "Performance", "Quality", "OEE"], [(v["site"], v["line"], stamp(v["end"]), *[pct(v[k]) for k in ("availability", "performance", "quality", "oee")]) for v in ops["shifts"]])}
    <h2>Procurement review</h2>
    {table(["Site", "Part", "Stock", "Lead days", "Waiting", "Proposed"], [(v["site"], v["sku"], v["qty"], v["lead"], v["waiting"], v["suggested"]) for v in ops["spares"] if v["suggested"]])}
    <p>For independent review. No purchase orders or equipment commands issued.</p>
    <p>Verified journal head at generation</p><code>{head}</code></html>"""
    return html


def write(s, path, site=""):
    html = s.call("report", dict(site=site))["html"]
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(
        os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w", encoding="utf8"
    ) as f:
        f.write(html)
    return {"file": str(path)}


def daily(s, folder):
    path = Path(folder) / (
        "fleet-" + datetime.now(timezone.utc).date().isoformat() + ".html"
    )
    if not path.exists():
        return write(s, path)
