# Validation and safety case for the laboratory prototype

The project is intended for isolated educational experiments. Its controller, estimated parameters, diagnostic messages and test thresholds are experimental. There is no assigned safety integrity level, road approval, production release or certification. Treat physical acceptance as open until independent review of the assembled rig. Avoid connecting to a vehicle, mains drive or operating plant.

## Requirements and test trace

| ID | Requirement | Evidence or acceptance check |
|---|---|---|
| CTL-01 | A trip requests zero duty and latches until a valid local clear. Startup cannot arm itself. | [Core tests](../firmware/native/core_test.cpp), [control](../firmware/include/control.hpp), [campaign](../reports/native-campaign.csv) |
| CTL-02 | Missing telemetry trips at 50 ms since last pair. Active service delays of 20 ms or more trip the controller. | [Controller tests](../tests/test_lab.py), [freeze-frame test](../tests/test_industry.py). Verify physical timing with independent acquisition. |
| CAN-01 | Reject mixed or stale sample pairs. Preserve sequence rollover. Refuse diagnostic writes. | Core tests and [edge checks](../firmware/native/edge_test.cpp) |
| HW-01 | A missing second meter or implausible load disables the metered measurement. | [I²C stub test](../tests/meter.cpp). Verify actual gain, polarity, sampling skew and identity on the bench. |
| RT-01 | Bound the receive batch and publisher queue. Report losses, peak execution and stack margin. | [Runtime](../firmware/src/runtime.hpp), eight CAN cross-builds. Record physical CAN counters before accepting deadlines. |
| HIL-01 | Verify node identity, scenario selection, tracking, trip time, latch, cadence and sequence continuity. | [Runner](../lab/serialio.py), [simulated node loops](../tests/firmware_loop.cpp). Three-board qualification remains open. |
| MOD-01 | Reset estimation on gaps. Keep learned status separate from protection. | [Adaptive and causal tests](../tests/test_industry.py), edge abstention test |
| SIG-01 | Reject invalid DAQ timing, identify injected bearing and rotor frequencies. | Fast acquisition and DAQ rejection tests with known synthetic signals |
| ML-01 | Keep whole machine histories separate and exclude future data from features. | Lifetime tests, [coverage and baseline report](../reports/life.json) |
| OPS-01 | Prevent duplicate alerts and orders, preserve confirmed incidents during rework and require comparable measurements for closure. | [Order and retry checks](../tests/test_fleet.py), [recovery checks](../tests/test_ops.py) |
| OPS-02 | Check synchronized metering, delivery constraints and C++ register interoperability. | [Power fixtures](../tests/test_meter.py), [RTU frame tests](../tests/test_rtu.py) |
| SEC-02 | Separate device and browser trust, reject replay and revoke credentials on recovery. | [Local TLS, session, release and restore checks](../tests/test_site.py) |
| SEC-01 | Reject bad signatures, role mismatch, image changes, SBOM changes and replayed counters. | Release tests, [temporary-key verification for eleven roles](../tools/check_release.sh) |
| LINE-01 | Preserve water balance and inhibit unavailable or blocked stages across 4,096 fault masks. | [Simulation results](../reports/line-injection.json), [firmware parser and receipt tests](../tests/test_line.py), [open physical checks](../hardware/industrial/pilot-checklist.md) |
| ML-02 | Match quantized current classifier outputs and require new inspection evidence after repair. | [Generated cases and inspection tests](../tests/test_evidence.py) |
| OPS-03 | Keep separate causes, supervise telemetry loss, enforce stock limits and recheck schedules. | [Reliability checks](../tests/test_reliability.py), [planning and reporting tests](../tests/test_planning.py) |
| SEC-03 | Detect duplicate or conflicting offline edits and reject replayed site reports. | [Sync and rollup tests](../tests/test_field_cloud.py), [offline browser test](../tools/check_mobile.py) |
| INT-01 | Restrict interfaces to observation. Reject unauthorized HTTP, write requests and stale data. | [Loopback tests](../integration/test_bridge.py), [Grafana checks](../tools/stack_test.py) |

## Preliminary failure mode and effects analysis

Priority describes review order. No measured occurrence or diagnostic coverage was available for a numeric risk priority number.

| Failure | Effect | Detection and mitigation | Residual action |
|---|---|---|---|
| Unexpected motion or stuck driver | Injury or mechanical damage | Idle startup, local permit on drive, trip latch | **Critical**. Independent power removal, guarding and qualified review with indicator loads before a powered test |
| Controller task hangs | Output can remain active | Timing monitor, watchdog reset and reported execution counters | **Critical**. Verify independent hardware inhibit and reset state with recorded timing |
| Shunt or temperature channel biased | Wrong protection decision | Plausibility checks, comparison with reference readings | **High**. Include independent thermal and current protection |
| Bus errors or missing sensor | Lost feedback | Pair validation, timeout, local latch and freeze frame | **High**. Validate outage and recovery on the isolated HIL rig |
| Wrong case or wrong board | Misleading validation or motion | Serial identity checks, explicit case keys and distinct CAN ranges | **High**. Physically segregate the power stage during HIL and check labels and traces |
| Corrupted or substituted update | Unexpected behavior | Signed image and inventory, role and minimum counter check | **High**. Protect trust roots and enforce verified boot and monotonic state on target |
| Load variation masks wear | False reassurance | Measured load, settling gate, frozen reference and adaptive estimate | **High**. Verify with known loads on independent machines |
| Edge or life model fails outside training domain | Late service or unnecessary downtime | Abstention, transfer tests, intervals and operator review | **High**. Collect actual failures and define acceptable miss and false alarm rates before use |
| Missing historian samples or faulty generated text | Misdiagnosis | Validity, source, local notes and raw recording | **Medium**. Inspect original evidence. Keep all model outputs advisory |

## Release evidence

1. Run `make test`, `make campaign`, `make endurance`, `make offline`, `pio run` and `make pcb` where tools are available. Inspect CI failures and preserve the commit SHA, seed, job logs and all failed runs.
2. Generate a per-role build inventory with `python tools/sbom.py controller > build/controller.cdx.json` after compiling. The inventory covers the image and selected PlatformIO components. It does not enumerate every source file inside bundled SDKs. CI tests signing with disposable credentials that are then removed.
3. For an offline verification drill, supply your own protected Ed25519 PEM key outside the repository. Use an independently pinned public key, a trusted record of the installed counter and a fresh bundle filename. The example signs version 4 and checks against installed version 3.

```bash
python -m lab.release sign controller .pio/build/controller/firmware.bin build/controller.cdx.json /private/signing.pem build/controller.json --counter 4
python -m lab.release verify controller .pio/build/controller/firmware.bin build/controller.cdx.json /private/trusted.pem build/controller.json --counter 3
```

An encrypted PEM can use a privately supplied `ECU_SIGN_PASSWORD`. The tool neither stores the counter nor installs firmware. Protect the key, firmware and approved version record from unauthorized changes. The host check is independent of [ESP32 secure boot](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/security/secure-boot-v2.html) and [device update validation](https://docs.espressif.com/projects/esp-idf/en/stable/esp32/api-reference/system/ota.html). Hardware revision, partition layout, recovery tests, flash protection and provisioning must be reviewed by the responsible engineer. No eFuse settings are changed.

The [wireless role](../hardware/industrial/README.md#controlled-updates) also has a separate device-bound release path. The controller, drive and other roles cannot receive images through that endpoint. Tests exercise an emulated recipient. Record actual board revision, bootloader configuration, physical recovery and brownout behavior before evaluating an update on hardware.

## Evidence still required for a powered release

Keep the risk review, interlock and stop measurements, wiring and PCB inspections, synchronized reference signals, full HIL output, prolonged thermal and communication tests, holdout results from new machines, measured edge runtime and reviewed firmware provenance together. A native endurance run advances the mathematical clock and cannot establish physical endurance, electromagnetic compatibility or real-time performance. Stop commissioning if any independent protective function is unavailable.
