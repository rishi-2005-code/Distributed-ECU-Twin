"""Inventory installed PlatformIO build components and this role's firmware image."""

import hashlib
import json
import sys
from importlib.metadata import version
from pathlib import Path


def main():
    role = sys.argv[1]
    root = Path.home() / ".platformio"
    image = Path(".pio/build") / role / "firmware.bin"
    parts = [
        {"type": "application", "name": "platformio", "version": version("platformio")}
    ]
    for file in [
        root / "platforms/espressif32/platform.json",
        *(
            root / "packages" / name / "package.json"
            for name in [
                "framework-arduinoespressif32",
                "toolchain-xtensa-esp32",
                "tool-esptoolpy",
                "tool-scons",
            ]
        ),
    ]:
        data = json.loads(file.read_text())
        parts.append(
            {
                "type": "framework" if "framework" in data["name"] else "application",
                "name": data["name"],
                "version": data["version"],
            }
        )
    firmware = {
        "type": "firmware",
        "name": "NeuroTwin-Industrial-Intelligence-" + role,
        "hashes": [
            {
                "alg": "SHA-256",
                "content": hashlib.sha256(image.read_bytes()).hexdigest(),
            }
        ],
    }
    print(
        json.dumps(
            {
                "bomFormat": "CycloneDX",
                "specVersion": "1.5",
                "version": 1,
                "metadata": {"component": firmware},
                "components": parts,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
