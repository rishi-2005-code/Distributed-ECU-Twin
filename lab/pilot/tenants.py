"""Render isolated, loopback-only site processes with a fixed database identity."""

import os
import re


def tenant_id(value):
    if not re.fullmatch("[a-z][a-z0-9-]{1,23}", value):
        raise ValueError("Supply a short lowercase tenant slug")
    return value


def identity():
    tenant = os.environ.get("NT_TENANT")
    if not tenant:
        return {}
    brand = os.environ.get("NT_BRAND", "NeuroTwin Industrial Intelligence")
    accent = os.environ.get("NT_ACCENT", "#13695b")
    if not re.fullmatch("[A-Za-z0-9][A-Za-z0-9 .&-]{1,49}", brand) or not re.fullmatch(
        "#[0-9a-fA-F]{6}", accent
    ):
        raise ValueError("Check the tenant brand and RGB accent")
    return dict(tenant=tenant_id(tenant), brand=brand, accent=accent)


def bind(s):
    key = identity().get("tenant") if not s.demo else None
    row = s.one("SELECT value FROM config WHERE name='tenant'", required=False)
    if row and row["value"] != key:
        raise ValueError("Database belongs to a different tenant")
    if key and not row:
        if s.one(
            "SELECT (SELECT COUNT(*) FROM assets)+(SELECT COUNT(*) FROM users)+(SELECT COUNT(*) FROM journal) AS n"
        )["n"]:
            raise ValueError("Provision a separate empty tenant database")
        s.sql("INSERT INTO config VALUES('tenant',?)", (key,))


def render(sites, out):
    if not sites or len(sites) > 100:
        raise ValueError("Supply one to 100 tenants")
    units = {}
    hosts = set()
    ports = set()
    for row in sites:
        slug = tenant_id(row["id"])
        name = "nt-" + slug
        host = row["host"].lower()
        port = row["port"]
        brand = row["brand"]
        accent = row["accent"]
        if (
            not re.fullmatch(r"(?:[a-z0-9][a-z0-9-]{0,61}[a-z0-9]\.)+[a-z]{2,24}", host)
            or type(port) is not int
            or not 1024 <= port <= 65535
        ):
            raise ValueError("Check the dedicated host and port")
        if host in hosts or port in ports or name in units:
            raise ValueError("Do not share tenant identities or endpoints")
        if not re.fullmatch(
            "[A-Za-z0-9][A-Za-z0-9 .&-]{1,49}", brand
        ) or not re.fullmatch("#[0-9a-fA-F]{6}", accent):
            raise ValueError("Invalid tenant branding")
        hosts.add(host)
        ports.add(port)
        units[name] = f"""[Unit]
Description=NeuroTwin Industrial Intelligence / {slug}
After=network.target

[Service]
User={name}
Group={name}
UMask=0077
StateDirectory={name}
StateDirectoryMode=0700
WorkingDirectory=/opt/neurotwin
Environment=NT_TENANT={slug}
Environment="NT_BRAND={brand}"
Environment="NT_ACCENT={accent}"
Environment=FLEET_ORIGIN=https://{host}
Environment=FLEET_PASSPORT_URL=https://{host}/fleet/
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart=/opt/neurotwin/.venv/bin/python -m lab fleet --db /var/lib/{name}/fleet.sqlite serve --port {port}
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
ProtectSystem=strict
PrivateTmp=yes
PrivateDevices=yes
ProtectHome=yes
RestrictSUIDSGID=yes
ProtectKernelModules=yes
ProtectControlGroups=yes
ProtectKernelTunables=yes
CapabilityBoundingSet=

[Install]
WantedBy=multi-user.target
"""
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    for name, text in units.items():
        (out / (name + ".service")).write_text(text)
    return dict(directory=str(out), units=list(units), installed=False)
