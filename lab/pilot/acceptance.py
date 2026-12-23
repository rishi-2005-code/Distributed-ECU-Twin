"""Qualification imports and reproducible pilot review packets."""

import hashlib
import json
import time
from datetime import datetime
from pathlib import Path

from ..fleet.analysis import number
from ..fleet.store import dump, note, sha
from ..plant_review import CHANNELS, review
from .ledger import insert
from .ledger import review as status

REFERENCES = {
    "ISO 17359 / ISO 13374": ["scope", "gateway", "instrument", "pilot"],
    "ISO 20816 (select applicable part)": ["instrument", "calibration"],
    "IEC 62443 / ISO 27001": ["release", "security", "rollback", "offline"],
    "ISO 50001": ["baseline", "savings", "meter"],
    "ISO 9001": ["component", "signoff", "maintenance"],
    "IEC 61508 / ISO 13849 (separate safety evaluation)": [
        "scope",
        "hil",
        "endurance",
        "environment",
    ],
}


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def qualify(s, folders, receipt, reference, instrument):
    assessment = review(folders, receipt, reference)
    h = assessment["serial_replay"]
    if assessment["missing"] or not h or h["nodes"] != 4 or h["replies"] != 5760:
        raise ValueError(
            "Need independent readings, idle and rotation captures, and all four serial nodes"
        )
    cfg = json.loads(instrument.read_text())
    serial = note(cfg["serial"])
    expiry = cfg["expires"]
    start = cfg["valid_from"]
    if (
        type(start) is not int
        or type(expiry) is not int
        or not 0 < start <= time.time() < expiry <= 253402300799
    ):
        raise ValueError("Check calibration validity")
    deviations = []
    for b in assessment["bench"]:
        date = datetime.fromisoformat(b["captured_utc"])
        if date.tzinfo is None or not start <= date.timestamp() <= time.time() + 5:
            raise ValueError("Check serial acquisition time and calibration validity")
        for k in CHANNELS:
            allowance = number(cfg["limit"][k], 1e-10)
            error = abs(b["measured_minus_reference"][k])
            uncertainty = number(cfg["uncertainty"][k], 1e-10)
            if error + uncertainty > allowance:
                deviations.append(
                    dict(
                        mode=b["mode"],
                        channel=k,
                        error=error,
                        uncertainty=uncertainty,
                        limit=allowance,
                    )
                )
    if deviations:
        raise ValueError("Outside limits. No evidence recorded. " + dump(deviations))
    key = assessment["asset"]
    with s.lock, s.db:
        s.sql("BEGIN IMMEDIATE")
        body = dict(
            reference=serial,
            summary="Serial captures compared with calibrated readings",
            bench=assessment["bench"],
            instrument=cfg,
            reference_sha256=digest(reference),
            spec_sha256=digest(instrument),
        )
        instrument_record = insert(
            s, key, "instrument", "host-import", body, sha(body), expiry
        )
        hil_record = insert(
            s,
            key,
            "hil",
            "host-import",
            dict(
                reference=h["sha256"],
                summary="Four serial nodes, 5760 decisions matched",
                receipt=h,
            ),
            digest(receipt),
        )
    return dict(
        asset=key,
        instrument=instrument_record,
        hil=hil_record,
        scope="Requires independent provenance and engineering review",
    )


def dossier(s, asset, out):
    with s.lock, s.db:
        s.sql("BEGIN")
        data = status(s, asset)
        head = s.audit()["head"]
        approved = {r["kind"] for r in data["records"] if r["status"] == "Accepted"}
        device = s.one(
            "SELECT d.id,d.version,d.enabled,r.version target,r.digest,r.state FROM devices d LEFT JOIN releases r ON d.id=r.device WHERE d.asset=?",
            (asset,),
            False,
        )
        current = {
            x["kind"]
            for group in data["checks"].values()
            for x in group
            if x["status"] != "Accepted"
        }
        packet = dict(
            report=data,
            device=device,
            journal_head=head,
            review_topics=[
                dict(
                    reference=name,
                    related_records=keys,
                    outstanding=sorted((set(keys) - approved) | (set(keys) & current)),
                )
                for name, keys in REFERENCES.items()
            ],
            scope="Review prompts only. Confirm applicability, edition, limits and evidence independently. This is not a conformity assessment.",
        )
    result = dict(schema=1, packet=packet, sha256=sha(packet))
    with out.open("x", encoding="utf8") as f:
        json.dump(result, f, indent=2, allow_nan=False)
    return dict(path=str(out), sha256=result["sha256"], journal_head=head)
