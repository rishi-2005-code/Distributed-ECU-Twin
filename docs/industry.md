# Industrial laboratory guide

Start with `make test` and `make demo` in the [README environment](../README.md). The same dashboard can replay one recording with `python -m lab serve --csv runs/drive.csv`. The **DC drive** tab follows the current sample. Capture quality covers the entire log. **Induction pump** is always a standalone simulation. **Maintenance** searches the local service notes and displays two independent evaluation reports.

## Which development is where?

| Priority | Implemented here | Acceptance work still needed |
|---|---|---|
| 1. Instrumented motor bench | [Measured-load firmware and capture procedure](hardware.md), per-machine recording evaluation | Assemble and calibrate a guarded rig. Obtain labelled runs on multiple machines and days |
| 2. Real-time scheduling | [Pinned FreeRTOS tasks](../firmware/src/runtime.hpp), bounded USB queue, watchdog, timing and loss frames | Record execution and bus latency under worst anticipated load |
| 3. Vibration and current | [Independent high-rate DAQ pipeline](../lab/rotating.py) and spectrogram | Qualify the acquisition hardware, bandwidth and synchronization |
| 4. HIL | [Serial runner](../lab/serialio.py) and [native evidence](../reports/native-campaign.csv) for 11 cases × 12 seeds | Execute on three isolated physical nodes and preserve traces |
| 5. Adaptive twin | [Extended and unscented Kalman filters and RLS](../lab/adaptive.py) | Compare estimates with independent instruments and uncertainty targets |
| 6. Expanded plant | [Three-phase induction motor and centrifugal pump](../lab/rotating.py) | Identify actual motor parameters and pump curves |
| 7. Embedded inference | [Fixed-point inputs and exported tree](../firmware/include/condition.hpp) on the gateway | Measure edge latency, agreement and alarm rates with field data |
| 8. Industrial interfaces | [Local OPC UA, MQTT, Modbus and REST](../lab/bridge.py), [historian](../compose.yaml) | Review deployment identities, certificates and network boundaries |
| 9. Safety and security | [Risk register and traceability](assurance.md), signed build verification, [passive CAN PCB](../hardware/hub/README.md) | Independent safety review, physical interlocks, hardware trust provisioning, environmental and EMC tests |
| 10. Prognostics and assistance | [Remaining-life model](../lab/life.py), [retrieval and optional generation](../lab/assistant.py) | Collect failure histories, assess coverage and review advice with maintainers |

The [protocol](protocol.md) documents the DBC, health CRC, read-only diagnostic identifiers and separate CAN FD, CANopen and J1939 file adapters. These have deliberately limited scope. See [assurance](assurance.md) for release restrictions.

## Reproduce an investigation

```bash
python -m lab run drag --out runs/drag.csv
python -m lab track --csv runs/drag.csv --filter ekf --out build/ekf.csv
python -m lab track --csv runs/drag.csv --filter ukf --out build/ukf.csv
python -m lab audit --case dropout
python -m lab ask "Why does current rise at fixed speed?" --csv runs/drag.csv
python -m lab pump rotor --burst build/acquisition.csv
python -m lab spectrum build/acquisition.csv > build/signature.json
python -m lab life
python -m lab decode hardware/capture.csv
make campaign
make endurance
```

Tracking exports current, RPM, case temperature, effective resistance, viscous friction in µN·m·s, generator torque, input power, model-based speed standard deviation and settled update count. Missing estimates appear as NaN in the CSV. Compare the same load before and after the change. The normal-reference residuals remain independent of the estimates. In the drag test the speed loop can conceal wear while the friction estimate rises.

The pump tab includes a valve restriction, voltage sag, extra shaft friction, rotor-current modulation and bearing-like modulation. Compare them against nominal. The last two are signal injections on settled operation. The operating curve stays unchanged in these two examples. The **400 V** line voltage exists only in a numerical model. Use supplied data or an approved isolated DAQ export for the analysis.

### Import data without changing the controller

| Input | Header and use |
|---|---|
| Field evaluation | `file,label,machine,day,onset_s` with paths relative to the manifest. Use `python -m lab field runs/manifest.csv`. |
| Fast DAQ | `s,x_mg,y_mg,z_mg,ia,ib,ic,rpm` for seconds, three acceleration axes in mg, three phase currents in A and shaft speed in RPM. Use `python -m lab spectrum runs/daq.csv --mains 50 --poles 4`. |
| Lifetime | `asset,hours,vibration_mg,temp_c,bus_a,failed` for complete training histories and separate ongoing assets. Use `python -m lab life --train runs/history.csv --live runs/active.csv`. |

For field scoring use a single known label after the onset in each recording. Supported labels are healthy, drag, imbalance, winding and bias. Use a distinct identity and date per data collection, and keep the original recordings unchanged. The scorer rejects identical file hashes. It treats the pre-onset interval as healthy, scores eligible windows, and requires two consecutive matching positive windows to time an alarm. False episodes per hour use 0.5 s per scored healthy hop. No result means missing evidence. An independent machine/day split and inspection labels are still required for evaluating a field-trained model.

Use synchronous, anti-aliased DAQ records of at least 2 s at 5–100 kHz with at least ten revolutions. The tool rejects more than 1.5% sampling jitter. It computes shaft orders, an envelope from the 950–2,000 Hz band, a short-time Fourier transform, six Haar detail energies, spectral kurtosis and slip sidebands of phase A. Three-axis and three-phase RMS values use mean-subtracted data. Sidebands are withheld when unresolved, near standstill, under excessive speed variation or when the carrier is absent. Frequency bins have finite resolution. A peak by itself cannot identify a defect. A 100 Hz CAN recording cannot replace a fast acquisition.

### Model cards and limitations

- **Adaptive DC observer.** Uses implicit electrical and mechanical propagation, nonlinear heat balance and linear sensor updates. The EKF propagates a Jacobian, the UKF propagates sigma points. Measurement gaps, invalid readings and trips reset estimation. RLS needs 30 settled samples before updates and assumes known motor constants and generator load. Treat speed sigma as model-based. Wrong load or efficiency can look like friction.
- **Edge model.** Run `python -m lab.edge` to regenerate the tree after building the simulator. Four class codes and three quantized features use a one-second window and 0.5 s hop once settled. The training and test simulations use separate seed sets. The 9-node tree scored macro F1 of 1.000 on 1,048 eligible synthetic test windows in this run. These windows are correlated. The native test separately checks 322 eligible late decisions across 24 scenarios including a run without a settled decision. This experiment cannot establish field accuracy. Bias and emergency trips are outside the edge classes.
- **Induction pump.** The per-phase equivalent circuit models slip-dependent rotor impedance, electromagnetic torque, a dynamic rigid shaft and intersection of head and system curves. Assumed coefficients represent one generic machine. It omits switching, saturation, cavitation and transient magnetic states. A separate 6.4 kHz burst tests current and vibration analysis. Calibration requires a measured speed–torque curve and head–flow data.
- **Hydraulic benchmark.** `python -m lab hydraulics --download` verifies the archive SHA-256, holds out one cooler condition at a time and scores internal pump leakage. Run without the flag to reuse the verified cache. The [report](../reports/hydraulics.json) shows pooled macro F1 0.738 and individual values from 0.540 to 0.996. The wide spread argues against extrapolating to another rig. Credit to N. Helwig, E. Pignanelli and A. Schütze, [Condition monitoring of hydraulic systems](https://doi.org/10.24432/C5CW21), UCI Machine Learning Repository, 2015. The repository provides transformed aggregate results and code. Raw measurements stay outside Git.
- **Remaining life.** Each asset has increasing operating hours, at least six nonterminal observations and, for completed histories, one final row flagged 1. Use 0 for all other flags. Supply at least 45 completed assets and disjoint active IDs. The training target is time to the known failure. The Extra Trees ensemble uses age, recent averages, slopes and changes since the first readings. Give each asset equal total training weight. Keep a consistent measurement cadence and failure definition. Censored training units are unsupported. Reserve whole assets for fitting, calibration and testing. For each calibration asset take the maximum absolute residual divided by the tree standard deviation floored at 5% of median training life. Use the finite-sample 90% conformal quantile of those scores to scale each band. The coverage assumption requires exchangeable full histories. The [original](../reports/life-v1.json) and [revised](../reports/life.json) synthetic runs use the same 36/12/12 split. Whole-history coverage changed from 8/12 to 11/12 and mean absolute error from 114.4 h to 93.39 h. Run `python -m lab life --audit` for a second seed with 300 additional simulated units. The 936.53 h mean band width on the original test makes this unsuitable for scheduling service. The short DC forecast concerns a vibration threshold only.
- **Assistance.** The CLI retrieves [reviewed local notes](service.md) by TF-IDF similarity and machine context, prioritizes latched faults and returns references with numeric evidence. The browser uses local keyword search for offline access. Optionally append `--ollama MODEL` to the ask command for a summary from a model already installed on loopback port 11434. The code requires a matching note ID and labels generated text unverified. Test coverage uses a simulated model response. Keep model inference local and review cited sources. No commands or recommendations are sent to an ECU.

## Local integration

Install `python -m pip install -r requirements-bridge.txt`. In a private shell, start a local feed with a randomly generated read token.

```bash
export ECU_API_TOKEN="$(openssl rand -hex 32)"
python -m lab bridge --case drag
```

Choose one input. The default simulation and `--csv runs/drag.csv` repeat in real time. `--device /dev/cu.GATEWAY` reads the existing USB feed. Only one process should own the serial port. These protocols carry sampled observations at roughly 4 Hz and can miss short events. Use the original CSV and bus traces for diagnosis.

| Client | Connection |
|---|---|
| REST | GET `http://127.0.0.1:8100/v1/sample` with header `Authorization: Bearer <ECU_API_TOKEN>`. Missing or stale feed returns HTTP 503 after authentication. |
| OPC UA | `opc.tcp://127.0.0.1:4840/ecu/`, namespace `urn:ecu:twin:lab`, object Drive. String node IDs use field names. Honor the valid flag and source. |
| Modbus TCP | `127.0.0.1:1502`, unit 1, function 04 only. Registers 0–7 carry RPM, signed centi-°C, mV, signed mA, duty in thousandths, state, fault mask and valid. |
| MQTT | Add `--mqtt 1883` with your own running loopback broker. Topic `ecu/lab/v1/sample`, QoS 1, no retention. Deduplicate by source and time within a run. |
| InfluxDB | Add `--influx` with a bucket-write `INFLUX_TOKEN` for a local InfluxDB 2 instance on port 8086. Organization ecu, bucket lab, measurement ecu. |

Check validity before using any sensor value. Invalid sensor fields become null in JSON and zero in register protocols. Never interpret such zeroes as valid measurements. These are loopback-only demonstration interfaces. OPC UA is anonymous without message security, and MQTT and Modbus have no transport encryption here. Do not forward the ports or expose the service on a shared network. Production deployment requires managed identities, encryption, broker access control and a reviewed segmentation policy.

### Historian demonstration

With Docker Compose v2, start in a fresh shell. This example uses simulated drag and does not attach a device.

```bash
source tools/lab-env.sh
docker compose up --build -d
python3 tools/stack_test.py
```

Open [Grafana on localhost](http://127.0.0.1:3300/d/ecu-lab) as admin using the shell variable `GRAFANA_PASSWORD`. Six panels read the provided InfluxDB connection. A one-time provisioning job creates independent read and write credentials for the lab bucket. The InfluxDB administrator token stays with setup. The stack retains 72 hours of history. Stop it with `docker compose down`. Keep the same environment for existing volumes, since setup credentials are generated only for a fresh store. For repeated use keep credentials in a private secret manager. Never publish them. For interface tests use `python -m pip install -r requirements-test.txt` and `python -m unittest discover -s integration -v`.
