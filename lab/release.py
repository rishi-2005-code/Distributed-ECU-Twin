"""Offline signing station for a single board role. No flashing or device key handling."""

import argparse
import hashlib
import json
import os
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization as keys
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)

ROLES = (
    "line_hil",
    "wireless",
    "recorder",
    "pump_rig",
    "controller",
    "plant",
    "gateway",
    "drive",
    "monitor",
    "electrical",
    "electrical_metered",
    "bench_gateway",
)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def metadata(image, role, version, sbom):
    if (
        role not in ROLES
        or type(version) is not int
        or version <= 0
        or not image.stat().st_size
    ):
        raise ValueError("Bad role, firmware or version")
    bom = json.loads(sbom.read_text())
    component = bom.get("metadata", {}).get("component", {})
    if (
        bom.get("bomFormat") != "CycloneDX"
        or component.get("type") != "firmware"
        # Accept historical inventories with their original signed component ID.
        or component.get("name") not in {
            "NeuroTwin-Industrial-Intelligence-" + role, "Distributed-ECU-Twin-" + role
        }
        or {"alg": "SHA-256", "content": digest(image)}
        not in component.get("hashes", [])
    ):
        raise ValueError("Need matching firmware role and digest in CycloneDX SBOM")
    return {
        "format": 1,
        "board": "esp32dev",
        "role": role,
        "version": version,
        "bytes": image.stat().st_size,
        "sha256": digest(image),
        "sbom_sha256": digest(sbom),
    }


def encode(fields):
    return json.dumps(
        fields, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode("ascii")


def sign(image, role, version, sbom, key):
    if not isinstance(key, Ed25519PrivateKey):
        raise ValueError("Use Ed25519")
    m = metadata(image, role, version, sbom)
    return {"manifest": m, "signature": key.sign(encode(m)).hex()}


def verify(image, role, floor, sbom, public, bundle):
    if not isinstance(public, Ed25519PublicKey):
        raise ValueError("Use Ed25519")
    try:
        m = bundle["manifest"]
        public.verify(bytes.fromhex(bundle["signature"]), encode(m))
        if (
            floor < 0
            or m["version"] <= floor
            or encode(m) != encode(metadata(image, role, m["version"], sbom))
        ):
            raise ValueError("Wrong role, digest or release counter")
    except (InvalidSignature, KeyError, TypeError) as e:
        raise ValueError("Invalid signed release") from e
    return m


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["sign", "verify"])
    p.add_argument("role", choices=ROLES)
    for name in ("image", "sbom", "key", "bundle"):
        p.add_argument(name, type=Path)
    p.add_argument(
        "--counter",
        required=True,
        type=int,
        help="New version for signing or highest installed version for verification",
    )
    a = p.parse_args()
    pem = a.key.read_bytes()
    if a.action == "sign":
        password = os.getenv("ECU_SIGN_PASSWORD")
        key = keys.load_pem_private_key(
            pem, password=password.encode() if password else None
        )
        b = sign(a.image, a.role, a.counter, a.sbom, key)
        with a.bundle.open("x") as f:
            print(json.dumps(b, indent=2), file=f)
    else:
        k = keys.load_pem_public_key(pem)
        print(
            json.dumps(
                verify(
                    a.image,
                    a.role,
                    a.counter,
                    a.sbom,
                    k,
                    json.loads(a.bundle.read_text()),
                ),
                indent=2,
            )
        )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as e:
        raise SystemExit(str(e))
