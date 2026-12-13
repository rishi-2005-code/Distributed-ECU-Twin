# Industrial recorder interfaces

[Operator setup](../../docs/fleet.md) · [Low-voltage recorder](../bench/README.md) · [ESP32 bench guide](../../docs/hardware.md)

The reference implementation supports the existing ESP32 recorder and a portable read-only register exchange. Physical construction, calibration, field qualification, secure boot provisioning and recovery tests remain outstanding. Keep this project on an isolated teaching bench.

## Wired acquisition

The [portable C++ endpoint](../../firmware/include/industrial.hpp) accepts one Modbus RTU read request, function 04, start address 0, quantity 30. The host reads a complete, latched snapshot from an explicit unit at 19,200 baud, 8E1. Other requests are ignored. CRC, unit, length and schema are checked. Register addresses below are zero based, with high word first. The CRC uses low byte first. The service implements a fixed application profile.

| Registers | Encoding | Field |
|---|---|---|
| 0, 1 | Two unsigned 16-bit values | Schema 0xEC01 and sensor fault mask |
| 2–3 | Unsigned 32-bit | UTC end in seconds since epoch |
| 4–19 | Eight binary32 values | Interval seconds, rpm, case °C, ambient °C, vibration mg RMS, A, kW, power factor |
| 20–27 | Four binary32 values | Accumulated hours, load %, flow m³/h, head m |
| 28, 29 | Two unsigned 16-bit values | Present bits 0–3 for the four optional values and reserved zero |

Build the fixture with `make build/rtu_test` and run `python -m unittest discover -s tests -p 'test_rtu.py'`. It passes a compiled C++ frame to the real decoder using a simulated serial link. With a matching commissioned isolated test recorder and a registered asset, `python -m lab fleet rtu PU1 /dev/cu.RECORDER --unit 1` reads one snapshot. Repeated records are rejected. A commercial instrument needs its own verified register mapping. The existing [Modbus TCP service](../../docs/industry.md#local-integration) has a separate eight-register schema. [Protocol reference](https://www.modbus.org/docs/Modbus_Application_Protocol_V1_1b3.pdf).

### Design for a different controller

The C++ header is independent of Arduino. An STM32H7 or industrial gateway port still needs the board support package, isolated UART direction control, RTU framing and timing, hardware clock, sensor drivers, fault mapping and atomic snapshot handoff. Evaluate a 24 V industrial supply with appropriate isolated conversion, a PT100 transmitter, an isolated simultaneous voltage and current acquisition system, an industrial vibration sensor, an isolated RS-485 interface and an enclosure matched to the installation. Validate offset, gain, alias rejection, channel skew, grounding, environmental ratings, isolation and EMC with qualified engineers. This is a design brief. No industrial PCB, protection rating or STM32 binary is claimed. The existing ESP32 sensor link is for low-voltage measurements only.

## Wireless recorder

`pio run -e wireless` builds the measurement-only ESP32 role. It shares the [recorder](../../firmware/src/recorder.hpp) and uses a dedicated [Wi-Fi task](../../firmware/src/wireless.hpp). It averages 1,000 samples per nominal ten seconds, computes vibration after removing the mean vector and forwards fault flags. The radio uses 120 volatile slots, about 20 minutes at nominal cadence. Reboots can lose queued samples. The overflow flag marks subsequent loss. Synchronize time before acquisition. The current firmware uses public NTP hosts. Sites with restricted networks must substitute approved time sources.

1. Create site users and register the recorder's asset as described in [the guide](../../docs/fleet.md). Keep device names unique. Use a private trusted collector certificate and a matching DNS name on an isolated test network.
2. Run `python -m lab fleet pair node01 1 PU1` for an installed version of 1. Treat the returned random secret as a credential. Do not commit it. The device and collector share this secret.
3. Start `python -m lab fleet collector --cert /private/collector.crt --key /private/collector.key`. The default is loopback port 8843. To accept an actual recorder, use `--listen` with only the dedicated test interface address and restrict ingress. The collector cannot serve the dashboard. It accepts authenticated HTTPS posts on `/edge`.
4. On a trusted USB connection to a new, unprovisioned recorder, run `python -m lab fleet provision node01 /dev/cu.RECORDER https://collector.example.invalid:8843/edge /private/ca.pem` after replacing the example hostname. Enter the test network credentials at the hidden prompts. Provisioning uses 230400 baud and stores settings in device NVS. The example does not provision flash encryption. Prevent untrusted physical access.
5. Check **Pilot & devices** for last contact and reported version. To revoke a device use an admin `disable` operation with its `device` ID. For a replacement matching that ID use `pair` with `--rotate` after disabling, then provision the replacement. Keep device backups and the working database protected.

For a separate host gateway, `python -m lab fleet spool node01 runs/batch.json` queues a list of records containing `t`, `version` and `reading`. Run `python -m lab fleet forward node01 https://collector.example.invalid:8843/edge --ca /private/ca.pem` with a real test endpoint and the corresponding secret supplied privately. Use a dedicated device identity per source. Keep the SQLite queue under access control. Each run attempts up to 1,000 ordered records. A failed receipt leaves data in the queue. The collector checks HMAC-SHA256 over the original body. It acknowledges exact retries, rejects conflicting or overlapping intervals and accepts timestamps up to seven days old or ten seconds ahead. An expired row requires operator reconciliation.

## Controlled updates

The default build can be compiled and tested with disposable signing keys. A field update additionally needs an independently commissioned [Secure Boot](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/security/secure-boot-v2.html) device, a compatible signed image, an A/B layout, [bootloader rollback support](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/system/ota.html), protected keys, recovery access and a supervised hardware trial. This repository never burns eFuses. ESP32 boot trust and the host Ed25519 release signature are separate.

- Generate the role-specific inventory with `python tools/sbom.py wireless > build/wireless.cdx.json`. If a production signing step changes the binary, bind both the inventory and the release signature to the actual final bytes. Follow the [release evidence procedure](../../docs/assurance.md#release-evidence) with role `wireless`. The CI signing key is disposable.
- On the trusted host run `python -m lab fleet stage node01 /private/wireless.bin /private/wireless.cdx.json /private/trusted.pem /private/release.json`. Staging checks role, signature, inventory, increasing version, image header and size. Separately authorize the exact staged counter with `python -m lab fleet authorize node01 2` for version 2. The two steps share the host trust boundary. Enforce any two-person approval requirement externally.
- A current authenticated packet can receive a device-bound signed descriptor. Firmware checks boot trust, HMAC, counter, partition size and digest. An image pending verification has a 120-second trial window for a fault-free upload before rollback is requested. A later packet reports the new version. Reported version is self-reported telemetry. Test failed downloads, a failed trial, interrupted power, bad clocks, full queues, recovery and physical rollback before accepting any device.

[Software tests](../../tests/test_site.py) cover signed staging, identity checks, simulated device fetch and version reporting, a real loopback TLS exchange, replay, queue retries, login and encrypted recovery. No Wi-Fi performance, radio range, field security, bootloader behavior or electrical compatibility has been verified on a board.
