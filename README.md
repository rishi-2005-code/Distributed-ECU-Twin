# NeuroTwin Industrial Intelligence

**Can a speed controller hide a failing motor?** In the shaft friction experiment the controller holds 1,800 rpm while the motor draws more current. A separate physics model estimates how a healthy machine would respond to the same drive command. The difference helps a classifier spot degradation before any protection trips.

This laboratory project combines a DC motor–generator simulator, a three-phase induction pump model, ESP32 firmware, CAN hardware-in-the-loop (HIL) tooling, adaptive digital twins, on-device inference and MATLAB/Simulink replay.

[NeuroTwin Industrial Intelligence experiments](docs/neuro.md) · [Plant twin and planning](docs/plant.md) · [Fleet and maintenance guide](docs/fleet.md) · [Industrial laboratory guide](docs/industry.md) · [Safety and validation](docs/assurance.md) · [ESP32 bench](docs/hardware.md) · [CAN breakout](hardware/hub/README.md) · [Automated checks](.github/workflows/verify.yml)

## Motor and pump workbench

**Can extra shaft drag hide lost flow?** Under **Fleet → Pump twin**, choose **Combined** at 85% speed. Compare the flow meter with the drive-only estimate and inspect the impeller in 3D. Replay 15 synthetic cases and explore how temperature and loading change the remaining-life estimate.

[Try the experiment and review limits](docs/pump.md) · [P1 carrier and bench](hardware/pump/README.md) · [Measured hydraulic benchmark](reports/pump-cycles.json) · [OEM equipment API](docs/oem-v1.yaml)

![Motor and pump twin showing a delivery restriction](docs/pump-twin.png)

Run `make offline` after installation and open `build/NeuroTwin-Pump-Twin.html`. On a separate site database, the same workspace accepts imported readings, plans maintenance, manages recorder policies, and verifies external pilot opinions. The board and bench are unbuilt designs. Customer operation and savings require independent evidence.

## Engineering studies

**Could a pump repair prevent an overflow?** In the synthetic storm experiment, restoring the second pump's modeled flow curve reduced overflow from 49.71% to 23.05% of 2,048 paired runs. Explore what still overflows and which assumptions drive the result.

[Open the walkthrough and measurement formats](docs/engineering.md) · [Inspect the two diagnostic models](reports/works-reader.json) · [Check the hardware tests](hardware/acquisition/test.v)

Run `make offline` after installation and open `build/NeuroTwin-Engineering.html`, or select **Fleet → Engineering**. Switch scenarios, inspect the motor start, compare repair and replacement costs, and download the pilot evidence summary. Simulated results are separate from reviewed customer records.

![Pump performance and storm overflow study](docs/engineering.png)

## Industrial pilot

[Field qualification, 90-day monitoring and independent meter review](docs/field.md) · [Experimental bearing lifetime comparison](reports/duration-study.json)

Open **Fleet ↗ → Readiness** and select **P-001**. Inspect the pump passport, see which sensor groups agree and review the evidence needed for a site trial. The demo leaves field checks empty. Site records need source material and an independent reviewer.

![Industrial readiness, evidence status and pilot targets](docs/industry-readiness.png)

| Review area | Evidence available now | Work remaining |
|---|---|---|
| Hardware | [Gateway board and enclosure](hardware/gateway/README.md), host checks for 5,760 serial decisions and calibrated captures | Fabricate and inspect the assembly, run the [physical tests](hardware/industrial/pilot-checklist.md) and qualify the installation |
| Commercial | Signed-in review of matched energy use, costs, payback and work orders | Agree the trial, tariff and baseline with a customer and verify savings on their meters |
| Deployment | [43,200 queued samples](reports/queue-replay.json) replayed with a restart and six dropped acknowledgements, encrypted OPC UA loopback, isolated site services | Complete a site recovery drill, check ERP interoperability and measure availability during a supervised trial |

[Run the pilot workflows](docs/pilot.md) · [Automatic fault onset example](reports/pilot-diagnosis.json) · [Measured lifetime interval audit](reports/bearing-intervals.json)

The external bearing duration baseline covered two of three held-out units throughout their recorded lives. Its mean interval width was 50.45 hours. Use remaining-life estimates for research. The lab checks do not demonstrate field readiness, safety certification or customer savings.

## How early must the conveyor restart?

Open **Fleet ↗ → Simulation**. At 08:08, the digital twin predicts a spill at 11:28 if the jam continues. Try clearing it at 11:26. The line still overflows as downstream equipment recovers. In this simulation the last spill-free clearance is **11:25**.

[Run the experiment](docs/neuro.md) to compare five scheduling strategies, inspect the graph model's diagnosis, simulate controller failover and review the battery and maintenance costs. The [commissioning report](reports/neuro-commission.json) shows which targets the simulated plant misses.

![NeuroTwin Industrial Intelligence replay and controller comparison](docs/neuro.png)

## Start on macOS or Linux

Use a C++11 compiler, Make and Python 3.11 or 3.12. On macOS the Xcode Command Line Tools provide the compiler and Make. Run the commands in the repository root.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
make test
make demo
```

Open [the local dashboard](http://127.0.0.1:8765) once the models finish fitting. The web interface runs locally and has no actuator control endpoint. Stop the server with Control-C. For a self-contained presentation, run `make offline`. Open `build/NeuroTwin-Industrial-Intelligence.html` for six plant scenarios or `build/NeuroTwin-Industrial-Intelligence-Bench.html` for the complete dashboard. The latter includes 11 DC scenarios at 1,800 rpm, six pump experiments, replay, FFT, spectrograms, local maintenance references, CSV export and a read-only fleet snapshot with a treatment-line replay.

### A three-minute demonstration

![Desktop dashboard showing the shaft friction experiment](docs/dashboard.png)

1. Select **Normal load changes** at 1,800 rpm. Click **Replay**. The generator load switches at 3, 10 and 16 seconds. Compare speed with current during a load change.
2. Switch to **Increasing shaft friction**. At 5 s friction begins to rise. At the end, measured speed is still about 1,800 rpm while the healthy model predicts around 2,074 rpm. The controller has compensated by raising duty.
3. Choose **Rotor imbalance**, select **FFT**, and scrub to 10 seconds. A peak near 30 Hz corresponds to one revolution per cycle. Watch the estimated time to the example 80 mg inspection limit.
4. Choose **CAN telemetry timeout**. The drive request falls to zero 50 ms after the last good pair. Even though data resumes, the fault stays latched.

## Follow a fault through a treatment plant

Open **Fleet ↗ → Plant twin**. A conveyor jam stops the simulated output at 08:00. At the default inflow the screen backs up at 08:14 and the wet well overflows at 11:28. Change the jam from 300 to 180 minutes and rerun it. The shorter jam produces no spill. Compare the three tariff strategies, then use **Planning** to review shift OEE and propose service slots.

![Sewage treatment plant with two pumps, two cutters and a simulated conveyor jam](docs/treatment-line.png)

- [Run the plant simulation](docs/plant.md) and inspect the [4,096 fault combinations](reports/line-injection.json). The simulator has no actuator outputs.
- [Compare current, thermal, visual and acoustic evidence](docs/plant.md#file-based-inspections). The [fixed-point classifier](reports/mcsa.json) was tested on generated waveforms.
- [Plan repairs and synchronize field notes](docs/plant.md#plan-and-verify-a-repair), [set up private site reporting](deployment/fleet/README.md) and [audit physical pilot evidence](hardware/industrial/pilot-checklist.md).

## From a motor alert to a verified repair

Choose **Fleet ↗** in the dashboard or run `python -m lab fleet demo` and open [plant operations](http://127.0.0.1:8780/fleet/). Select **P-001** to inspect a suspected bearing problem. Open **Work orders**, confirm an inspection, schedule the work and check stock. Log a repair, generate three new training observations, then verify recovery. Check **M-005** to see a sensor failure handled separately.

![Training fleet with an interactive schematic, energy totals and a selected pump passport](docs/fleet.png)

- [Operations and site setup](docs/fleet.md) covers multiple sites, the 3D view, machine QR codes, inspections, approvals, stock forecasts, maintenance references, five ERP payload templates, role-based sign-in, backups and the pilot scorecard.
- [Energy and condition models](docs/fleet-models.md) covers operating-point baselines, cross-site aggregation, failure probabilities, measured power inputs, pump duty planning, carbon estimates and model comparisons.
- [Recorder interfaces](hardware/industrial/README.md) covers the Wi-Fi ESP32 role, authenticated collection, controlled firmware updates and a portable RS-485 register endpoint.
- [The scale exercise](reports/fleet-scale.json) checks 1,000 simulated machines over 12,000 observations. Repeat it with `python tools/fleet_trial.py --size 1000`.

The training fleet uses generated data. The site service starts empty and requires separate enrolment. External delivery requires a configured, authorized host action. No ERP account, site measurements or operating equipment are bundled.

## Motor recording and validation

The [6 V bench design](hardware/bench/README.md) includes a sensor PCB, motor mount, guard concept, ESP32 firmware and supervised commissioning checklist. Physical validation is open. After `make test`, try the synthetic recorder in an unused folder.

```bash
python -m lab bench demo --out runs/example
python -m lab bench audit runs/example
python -m lab life --audit
```

Open **Maintenance** to explore 9,216 measured vibration recordings from 15 external bearings. The [validation guide](docs/validation.md) shows where the model loses to a simple baseline and how two locally installed language models performed. The [recording path](lab/bench.py) keeps synthetic examples out of serial history exports.

## Explore the industrial extensions

![Three-phase pump model and simulated bearing vibration](docs/pump.png)

- **DC drive** shows estimated friction and winding resistance, capture quality and pre-trip readings. Compare the EKF and UKF with the [tracking commands](docs/industry.md#reproduce-an-investigation).
- **Induction pump** shows operating points and high-rate vibration and phase current analysis. Choose rotor modulation to see sidebands, then valve restriction to compare flow and head.
- **Maintenance** shows [measured bearing traces, hydraulic results and synthetic remaining life](docs/validation.md). Search the service notes or run `python -m lab ask "Why did telemetry stop?" --case dropout`.
- **Integration** includes eleven ESP32 builds, a [CAN database](hardware/ecu.dbc), a passive PCB and printable carrier, [local industrial interfaces](docs/industry.md#local-integration), a Docker historian, and [signed build verification](docs/assurance.md#release-evidence).

## How it fits together

```mermaid
flowchart TD
    R["Real sensors or virtual plant"] -->|Motion and power| B["CAN network"]
    B --> C["Local speed and cooling ECU"]
    C -->|Duty and status| B
    C -->|Bench PWM| D["Guarded low-voltage rig"]
    D --> R
    B -->|HIL command| P["Real-time plant board"]
    P -->|HIL feedback| B
    B --> G["USB gateway"]
    G --> T["Python observer and maintenance models"]
    T --> U["Replay dashboard and logs"]
```

Use either the virtual plant or the guarded bench. Each has its own CAN ID range. The desktop experiment runs the same C++ control and model code in one process. The host integration tests run three firmware loops with mocked I/O. In a hardware test, the controller, simulator and gateway run on separate boards.

| Task | Entry point |
|---|---|
| Compute trajectories and save a session | `python -m lab run drag --out runs/drag.csv` |
| Reopen a stored session | `python -m lab serve --session 1` |
| Replay a CSV | `python -m lab serve --csv runs/drag.csv` |
| Calibrate on known healthy data | `python -m lab run healthy --out runs/good.csv` then `python -m lab calibrate runs/good.csv` |
| Apply calibration | `python -m lab serve --motor build/motor.json` |
| Reproduce scores and confusion matrices | `make report` |
| Compile every ESP32 role | `python -m pip install platformio` then `make firmware` |
| See CLI options | `python -m lab --help` and `python -m lab run --help` |

Run and capture commands append to `runs/lab.sqlite`. Each CSV export replaces its chosen filename. Use a separate name for each experiment. Running the simulation, dashboard, evaluation or offline export requires `make build/sim` at least once. `make test` already builds it.

## Evidence and limits

- [Validation results](reports/validation.md) compare thresholds, model residuals, a raw-feature forest and the hybrid forest. The [machine-readable scores](reports/benchmark.json) include a shifted test with extra measurement error. The DC drive scores are synthetic. The independent [hydraulic benchmark](reports/hydraulics.json) uses measured UCI data from a different rig. The [lifetime report](reports/life.json) covers all 12 original synthetic histories and 993 of 1,000 fresh simulated histories. Mean interval width on the original test is 890.06 h. These estimates are too broad for maintenance scheduling.
- [Model and research notes](docs/method.md) describe the physics, feature windows, calibration assumptions, experiment design and MATLAB workflow.
- [Bench guide](docs/hardware.md) specifies the parts, pin assignments, isolated HIL procedure, timing checks and physical commissioning steps.
- [CAN protocol](docs/protocol.md) defines frame packing, scheduling, fault masks and serial commands.

**Verification boundary.** The software tests exercise the C++ core, three CAN firmware roles and the treatment-line serial parser with in-memory I/O, data pipeline and synthetic classifiers. All eleven PlatformIO targets have been cross-compiled. The [132-case campaign](reports/native-campaign.csv) uses mocked I/O, and the [24-hour endurance run](reports/endurance.json) uses accelerated simulated time. Real wiring, CAN deadlines, plant parameters, protection performance and model accuracy need bench measurements. MATLAB and Simulink have a separate verification job. The AI has no authority to move a motor or clear a fault.

This is a teaching and research prototype for an isolated laboratory rig. Keep it off vehicles and operational machinery. Use independent hardware protection and a supervised test procedure before any powered experiment.

## Recorder evidence troubleshooting

See [recorder troubleshooting](docs/recorder-troubleshooting.md) for CRC, timing, sequence and integrity rejection guidance. The recorder tests use generated software fixtures to verify metadata rejection, bounds, digest checks, sequence discontinuity and modification detection. They do not demonstrate hardware readiness. Preserve rejected sessions as evidence; never rewrite a raw capture to force acceptance.
