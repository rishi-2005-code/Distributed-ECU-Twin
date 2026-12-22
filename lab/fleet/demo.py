"""A deterministic educational fleet. No field samples or plant connections."""

import time

from ..rotating import pump
from .analysis import CAUSES
from .store import Store


def demo(n=18):
    if not 1 <= n <= 5000:
        raise ValueError("Use 1–5000 assets")
    s = Store(demo=True)
    now = int(time.time()) - 5
    sim = pump()
    base = float(sim["input_w"][-1] / 1000)
    flow = float(sim["flow_lps"][-1] * 3.6)
    head = float(sim["head_m"][-1])
    with s.db:
        for site in ("North", "South"):
            for part, _, _ in CAUSES.values():
                s.sql(
                    "INSERT INTO parts VALUES(?,?,?,?,?)",
                    (site, part, 0 if part == "SENSOR" else 3, 14, 2),
                )
        for family in ("P4", "M4", "F4"):
            s.sql(
                "INSERT INTO manuals VALUES(?,?,?,?)",
                (
                    "DEMO." + family,
                    "ALL",
                    family + " • training reference",
                    "Review a matched load interval and the most recent inspection. Verify the sensor baseline before assigning a physical cause.",
                ),
            )
            s.db.executemany(
                "INSERT INTO histories VALUES(?,?,?,?)",
                [
                    (f"sim-{family}-{i}", family, 501 + 53 * i, i % 5 != 0)
                    for i in range(100)
                ],
            )
            # Fixed landmark condition captured before each synthetic exit.
            for condition, step in [("Normal", 55), ("Inspect", 30), ("Urgent", 18)]:
                for j in range(160):
                    uid = f"study-{family}-{condition}-{j}"
                    s.sql(
                        "INSERT INTO histories VALUES(?,?,?,?)",
                        (uid, family, 1010 + step * j, j % 5 != 0),
                    )
                    s.sql("INSERT INTO landmarks VALUES(?,?,?)", (uid, 1000, condition))
        for i in range(n):
            kind = ["pump", "motor", "fan"][i % 3]
            family = kind[0].upper() + "4"
            key = f"{family[0]}-{i + 1:03}"
            site = "North" if i % 2 == 0 else "South"
            s.register(
                dict(
                    id=key,
                    name=["Return pump", "Conveyor", "Cooling fan"][i % 3]
                    + " "
                    + str(i // 3 + 1).zfill(2),
                    kind=kind,
                    site=site,
                    family=family,
                    line="Bay-" + str(i % 4 + 1),
                    installed="2025-02-01",
                    serial="SIM-" + str(5000 + i),
                    tariff=8.1,
                    carbon=0.70,
                    downtime_inr_h=7200 + 350 * i,
                    repair_inr=9800,
                    outage_h=3,
                    expected_seconds=3600,
                    target_kwh_m3=base / flow if kind == "pump" else None,
                )
            )
            if kind == "pump":
                from ..pilot.ledger import handle

                handle(
                    s,
                    "nameplate",
                    dict(
                        asset=key,
                        serial="SIM-" + str(5000 + i),
                        manufacturer="Simulation lab",
                        model="P4 training pump",
                        datasheet="Demonstration curve",
                        rated_kw=7.5,
                        rated_rpm=1470,
                        rated_volts=415,
                        rated_amps=16,
                        warranty_until="2030-01-01",
                        curve=[[0, 1.32 * head], [flow, head], [1.6 * flow, head / 2]],
                    ),
                    "demo",
                )
            for j in range(12):
                load = 1 + 0.006 * ((i + j) % 3 - 1)
                power = (
                    (base if kind == "pump" else (7 if kind == "motor" else 4))
                    * (1 + i % 5 / 20)
                    * load
                )
                x = dict(
                    rpm=1470 + i % 4,
                    temp_c=47 + (i + j) % 3,
                    ambient_c=27,
                    vibration_mg=9 + load * 4,
                    amps=power * 1.75,
                    kw=power,
                    seconds=3600,
                    hours=993 + i % 15 * 113 + j,
                    load_pct=70,
                    pf=0.88,
                    kvar=0.54 * power,
                    thd_pct=3.7,
                    imbalance_pct=1.1,
                    voltage_imbalance_pct=1.2,
                )
                if kind == "pump":
                    x.update(flow_m3h=flow * (1 + i % 5 / 20), head_m=head)
                else:
                    x["output_units"] = 100
                if j == 8:
                    m = s.propose(key)
                    s.confirm(key, m["id"])
                if j >= 9:
                    if i % 18 == 0:
                        x.update(
                            vibration_mg=25,
                            kw=power * 1.35,
                            amps=x["amps"] * 1.3,
                            bearing_mg=40,
                        )
                    if i % 18 == 1:
                        x.update(temp_c=54, imbalance_pct=10)
                    if i % 18 == 4:
                        x["flags"] = 2
                    if i % 18 == 9:
                        x.update(kw=power * 1.26, amps=x["amps"] * 1.26)
                    if i % 18 == 12:
                        x.update(vibration_mg=20, shaft_mg=38)
                s.add(key, now - 3600 * (11 - j), x, "synthetic")
        from .operations import DEFAULT, profile, register

        for site in ("North", "South"):
            profile(s, dict(site=site, hourly=DEFAULT))
            if n == 1 and site == "South":
                continue
            register(
                s,
                dict(
                    site=site,
                    line="Bay-1" if site == "North" else "Bay-2",
                    end=now,
                    planned_min=480,
                    run_min=427,
                    ideal_hourly=60,
                    output=400,
                    accepted=394,
                ),
            )
        s.log("simulator", "seed", detail=dict(count=n))
    return s
