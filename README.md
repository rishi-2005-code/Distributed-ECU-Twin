# Distributed ECU Twin

**Can a speed controller hide a failing motor?** In the shaft friction experiment the controller holds 1,800 rpm while the motor draws more current. A separate physics model estimates how a healthy machine would respond to the same drive command. The difference helps a classifier spot degradation before any protection trips.

This project includes a DC motor–generator simulator, ESP32 firmware, a CAN hardware-in-the-loop (HIL) test runner, an independent digital twin, maintenance models, a local dashboard and MATLAB/Simulink replay tools.

![Desktop dashboard showing the shaft friction experiment](docs/dashboard.png)

## Start on macOS or Linux

Use a C++11 compiler, Make and Python 3.11 or 3.12. On macOS the Xcode Command Line Tools provide the compiler and Make. Run the commands in the repository root.

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
make test
make demo
```

Open [the local dashboard](http://127.0.0.1:8765) once the models finish fitting. The web interface runs locally and has no actuator control endpoint. Stop the server with Control-C. For a self-contained presentation, run `make offline` and open `build/ECU-Demo.html`. It includes the 11 precomputed scenarios at 1,800 rpm, replay, FFT and CSV export.

### A three-minute demonstration

1. Select **Normal load changes** at 1,800 rpm. Click **Replay**. The generator load switches at 3, 10 and 16 seconds. Compare speed with current during a load change.
2. Switch to **Increasing shaft friction**. At 5 s friction begins to rise. At the end, measured speed is still about 1,800 rpm while the healthy model predicts around 2,074 rpm. The controller has compensated by raising duty.
3. Choose **Rotor imbalance**, select **FFT**, and scrub to 10 seconds. A peak near 30 Hz corresponds to one revolution per cycle. Watch the estimated time to the example 80 mg inspection limit.
4. Choose **CAN telemetry timeout**. The drive request falls to zero 50 ms after the last good pair. Even though data resumes, the fault stays latched.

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

- [Validation results](reports/validation.md) compare thresholds, model residuals, a raw-feature forest and the hybrid forest. The [machine-readable scores](reports/benchmark.json) include a shifted test with extra measurement error. All reported scores come from synthetic data.
- [Model and research notes](docs/method.md) describe the physics, feature windows, calibration assumptions, experiment design and MATLAB workflow.
- [Bench guide](docs/hardware.md) specifies the parts, pin assignments, isolated HIL procedure, timing checks and physical commissioning steps.
- [CAN protocol](docs/protocol.md) defines frame packing, scheduling, fault masks and serial commands.

**Verification boundary.** The software tests exercise the C++ core, three firmware roles with in-memory I/O, data pipeline and synthetic classifiers. All seven PlatformIO targets have been cross-compiled. Real wiring, CAN deadlines, plant parameters, protection performance and model accuracy need bench measurements. MATLAB and Simulink have a separate verification job. The AI has no authority to move a motor or clear a fault.

This is a teaching and research prototype for an isolated laboratory rig. Keep it off vehicles and operational machinery. Use independent hardware protection and a supervised test procedure before any powered experiment.
