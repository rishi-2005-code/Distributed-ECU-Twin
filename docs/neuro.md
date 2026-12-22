# NeuroTwin Industrial Intelligence experiments

A conveyor jams at 08:00. How much time is left before the wet well spills, and how early must the conveyor restart to prevent it? NeuroTwin Industrial Intelligence follows the blockage back through a screen, two cutters, a buffer and two pumps. The treatment line, motor data and fault histories in these experiments are simulated. The web application never sends an actuator command.

## Run the demo

After [installing the project dependencies](../README.md#start-on-macos-or-linux), run these commands from the repository root.

```bash
make all
python -m lab fleet demo
```

Visit [Plant operations](http://127.0.0.1:8780/fleet/) and select **Simulation**. The main motor dashboard also links here through **Fleet ↗**. For a presentation without a server, run `make offline` and open `build/NeuroTwin-Industrial-Intelligence.html` in a browser. That file includes six selectable replays. Custom calculations and the fleet copilot require the local service.

1. Start with the five-hour conveyor jam. Drag to rotate the plant, then press **Play**. Red shows lost drives or a jammed conveyor. Watch the screen fill and the upstream stages lose capacity.
2. Compare **Thermal estimate** with **Vibration proxy**. Heating follows a simplified duty model. The animation exaggerates vibration for visibility. Both overlays are illustrative. Browsers without WebGL use a projected diagram.
3. Change the duration from 300 to 180 minutes and click **Run study**, or choose the three-hour offline case. The outcome changes from 17.123 m³ spilled to zero. The forecast at 08:08 stays the same because the first eight minutes are identical.
4. Compare **Control**, **Power & costs**, **Motor calibration** and **ECU tests**. **Export study** saves a JSON record of the scenario and results.

![NeuroTwin Industrial Intelligence replay with the jammed conveyor, motor status and control alternatives](neuro.png)

## Read the countdown

The [default study](../reports/neuro-example.json) starts at 9.4 m³/h base inflow. At 08:08, the simulator freezes the observed state and assumes the fault persists until midnight. It predicts a first spill at **11:28**, 200 minutes away. A separate replay tries clearing the fault at every remaining minute and accounts for recovery. The last spill-free clearance is **11:25**. Clearing at 11:26 already leaves too much water upstream.

The 41 inflow trials vary future base flow uniformly across ±10%. The 5th and 95th percentiles are 11:14 and 11:43. These are sensitivity results under chosen assumptions. They carry no field coverage guarantee. A missing forecast means no spill within the simulated day. The display omits a single clearance deadline when several disjoint windows work. The separate [bearing lifetime experiment](validation.md) estimates a different quantity.

```bash
python -m lab neuro study --mask 16 --start 480 --duration 300 --inflow 9.4 --policy 0 --spread 0.1
python -m lab neuro study --duration 180 --full > build/short-study.json
python -m lab neuro sweep > build/sweep.json
```

Start minutes range from 8 to 1372. Allow at least eight minutes of fault observation and end the event by midnight. Policy 0 rotates the lead drive, 1 shifts pumping off peak and 2 shifts pumping and cutting. Use `python -m lab plant --help` for fault bits. The [6,480-run sweep](../reports/neuro-sweep.json) checks six inflows, three fixed policies and 360 durations each. For the default inflow and rotation, 206 minutes is the shortest jam producing a spill.

## Compare dispatch strategies

All five strategies use [the same plant model](../firmware/native/line_model.hpp). A schedule can compete on price only if it preserves accepted output and causes no additional overflow against fixed rotation. **Eligibility alone does not guarantee zero spill.**

| Strategy | Bill before solar | Spill (m³) | Accepted (m³) | Eligible |
|---|---:|---:|---:|---|
| Fixed rotation | ₹767.68 | 17.12 | 213.00 | Yes |
| Shift pumping | ₹724.18 | 21.32 | 209.28 | No |
| Shift pumping and cutting | ₹724.18 | 21.32 | 209.28 | No |
| Q-learning | ₹746.76 | 21.32 | 212.47 | No |
| Model predictive control | ₹772.32 | 15.72 | 218.04 | Yes |

[Q-learning](../firmware/native/neuro.cpp) uses 216 discrete states and trains over 800 simulated days of normal operation and conveyor jams. During peak tariff periods it selects one of three policies every 15 minutes. The loss includes electricity, starts, overflow and changes in stored volume. Predictive control tests all 27 three-step sequences over 45 minutes, applies the first 15 minutes, then replans. It assumes the current fault persists over the forecast horizon. Neither policy changes firmware.

## Diagnose a trace and forecast propagation

```bash
python -m lab plant --mask 16 --trace build/jam.csv
python -m lab neuro diagnose build/jam.csv --onset 480
python -m lab neuro cypher > build/stages.cypher
```

Use a new CSV path for each recording. The diagnosis needs 16 contiguous one-minute observations from onset − 8 through onset + 7. Supply columns `minute,wet,buffer,screen,in_m3h,pump_m3h,cut_m3h,out_m3h,kw,quality,levels`. Volumes are in m³, quality is a fraction and levels is the switch bitmask. The function does not read fault labels or subsequent outcomes. Onset must already be known.

The [directed graph network](../lab/neuro/graph.py) combines each stage's measurements with upstream and downstream features twice. It ranks three possible causes and scores four events over the next hour. The events are high volume at the wet well, buffer or screen and negligible outlet flow for over half an hour. The [Neo4j export](../examples/neuro/stages.cypher) contains four stages and six directed relationships. CI imports it twice into a disposable database to test repeatability. Inference runs locally without a database.

On 480 held-out synthetic windows the top cause was correct **382 times (79.6%)**. The model confused some pumping failures with shared power losses. The [training report](../reports/neuro-training.json) includes the full confusion matrix, event rates and Brier scores. Scores are uncalibrated. Treat combined faults, unusual inflows and field records as exploratory.

### Reproduce training and test another model

```bash
python -m pip install -r requirements-research.txt
python -m research.neuro train --out build/models
python -m lab neuro diagnose build/jam.csv --onset 480 --onnx
```

Training produces `plant-model.json`, `graph.onnx` and `metrics.json`. The app loads [the reviewed JSON weights](../research/plant-model.json) with NumPy. The ONNX command runs [the included graph](../research/graph.onnx) with ONNX Runtime. The largest absolute difference from PyTorch logits across the test set was 0.00000286.

Fourteen rounds of sample-weighted federated averaging use three simulated sites with 384, 480 and 432 histories. To test separate training runs, prepare one NumPy archive per site. Each contains a finite `windows` array shaped `[N,76,10]` with the CSV fields above excluding minute. The first 16 rows are observed and the final 60 provide event labels. The integer `root` array has shape `[N]`. Labels 0 through 7 mean normal flow, pumping loss, cutting loss, conveyor jam, inlet surge, level signal fault, shared power loss and quality loss respectively.

```bash
python -m research.neuro local --site West --data west.npz --out build/west.json
python -m research.neuro local --site East --data east.npz --out build/east.json
python -m research.neuro merge --out build/merged.json build/west.json build/east.json
python -m lab neuro diagnose build/jam.csv --onset 480 --candidate build/merged.json
```

Updates include site ID, parent fingerprint, sample count and weights. For another round, pass the same `--base build/merged.json` to all local and merge commands and use fresh output paths. Duplicate sites and mismatched parents fail validation. The experiment has no automatic promotion, secure aggregation or differential privacy. Model updates may reveal information about training records.

## Calibrate the separate DC twin

```bash
python -m lab run drag --out build/drag.csv
python -m lab neuro identify build/drag.csv
```

The 100 Hz gateway path checks timestamps, sequence numbers, speed, load and validity. It requires a 30-sample settling period and at least three complete 50-sample windows. A recursive Bayesian filter tracks resistance and viscous friction with fixed noise assumptions. Its interval widths reflect those assumptions. Estimates stay separate from ECU settings.

The [physics-informed neural network](../research/neuro.py) uses steady-state voltage and torque residuals at 6,000 synthetic points, including 150 with labelled parameters. On 1,000 independent synthetic points the mean absolute errors were 0.0254 Ω and 3.65 µN·m·s/rad. The motor constants and sensor scaling apply to this DC experiment. The treatment line uses a separate power and flow model.

## Exercise the redundant controller

```bash
python -m lab neuro commission --seed 31 --spec examples/neuro/commission.json
python -m lab neuro commission --strict
```

The [acceptance report](../reports/neuro-commission.json) passes normal flow, a three-hour jam and loss of one pump and one cutter. **The five-hour jam fails the zero-spill requirement.** Strict mode exits with code 1 for this example. The default command prints the failed target and returns an error for firmware mismatches. Edit a copy of the [case file](../examples/neuro/commission.json) to test different requirements.

The host test sends one reset, 32 arbitration steps and 512 generated boundary cases. All 545 responses matched the independent expectations. The [voter](../firmware/include/redundancy.hpp) can transfer to standby after two primary misses and requires three matching samples to recover from a disagreement. The [ESP32 implementation](../firmware/src/line_node.hpp) runs the voter in a FreeRTOS task. Only `commission --device PORT` opens a serial port. It expects the isolated `line_hil` test firmware at 230400 baud. The host check does not measure real-time performance, controller independence or physical failover.

### Inspect a saved CAN FD trace

```bash
echo '[{"us":10000,"id":304,"seq":1,"bytes":16,"profile":"line-v1"},{"us":30000,"id":304,"seq":3,"bytes":16,"profile":"line-v1"}]' > build/frames.json
python -m lab neuro monitor build/frames.json --approved line-v1
```

This example reports a heartbeat gap and a sequence discontinuity. The passive reader checks identifiers 0x130, 0x138 and 0x180, legal payload lengths, profile, sequence modulo 256 and a 10 ms period with ±20% tolerance. It reads local JSON only. The virtual CAN FD model assumes 500 kbit/s arbitration and 2 Mbit/s data, with no bit stuffing or physical bus errors. Flags describe anomalies and cannot establish intent.

## Review maintenance evidence

Open **Twin & copilot**, choose P-001 and ask “Explain this vibration trend”. The service combines up to six current observations with retrieved service notes, manuals, file inspections and verified repairs on machines in the same family. It withholds current trend claims for stale or flagged data. Trend, peer repair and sensor fault questions restrict excerpt selection to the relevant evidence type. Other references remain visible for human review. The optional local language model can select a cited sentence. The operator retains the underlying readings and references.

```bash
python -m tools.check_copilot
FLEET_OLLAMA=qwen2.5:0.5b python -m tools.check_copilot
```

The second command requires [Ollama and installed local weights](validation.md). The [copilot workflow](../.github/workflows/copilot.yml) creates and verifies a synthetic peer repair, then asks three questions. It checks inference and records topic agreement separately. On a first run before filtering, Qwen2.5 0.5B chose the intended source for [one of three questions](https://github.com/rishi-2005-code/Distributed-ECU-Twin/actions/runs/50825179050). Filtering can leave a single candidate source. A successful response then verifies the integration and cannot establish diagnostic accuracy.

## Compare power and maintenance costs

```bash
python -m lab neuro study --pv 8 --capacity 16 --repair 15000 --replacement 82000 --loss-hour 7200
./build/line 16 480 300 9.4 0 0 > build/line.csv
```

The [energy model](../lab/neuro/energy.py) balances load, solar, grid, curtailment, conversion losses and stored energy each minute. The example uses an 8 kW solar array, 97% DC conversion, 96% solar inverter efficiency and a 16 kWh battery with a 6 kW converter. Storage starts at 50%, operates between 10% and 90%, charges from surplus and discharges during peaks at 95% efficiency each way. The simulated bill is ₹417.37. Restoring the initial stored energy at off-peak prices raises it to ₹457.79.

The separate five-year comparison discounts at 8% and repeats the selected day's load 365 times a year at ₹8/kWh. It ranks repair, replacement and deferral using assumed incident rates, relative efficiency and planned downtime. Replace the illustrative assumptions before considering any business decision.

After generating `build/line.csv` above, run this in MATLAB with Simulink from the project root.

```matlab
addpath('matlab')
check_neuro('build/line.csv','reports/neuro-example.json')
```

[The independent replay](../matlab/check_neuro.m) checks grid energy, cost and the battery trajectory and writes `build/NeuroTwinStorageReplay.slx`.

## Package the study service

```bash
docker build -f deployment/neuro.Dockerfile -t neuro-study:local .
docker run --rm --read-only -p 127.0.0.1:8080:8080 neuro-study:local
```

The [stateless worker](../deployment/neuro_worker.py) provides `GET /health` and `POST /study`. Send `{}` for the default study. No site credentials or hardware access are needed. The [Kubernetes example](../deployment/neuro.yaml) uses ClusterIP and 2–6 replicas. A trial cluster needs the image on each node or an authorized registry, CPU metrics and an enforcing network policy provider. Only same-namespace clients labelled `neuro-client: approved` are allowed by that policy. CI validates the resource schemas and tests Docker locally. Cluster rollout and physical [pilot validation](../hardware/industrial/pilot-checklist.md) remain separate.

### Rebuild the offline renderer

The project includes a compressed Three.js bundle and [its license](../web/fleet/vendor/THREE-LICENSE.txt). Normal use requires no npm install. To rebuild from [the entry module](../tools/three-entry.js), run the following.

```bash
npm install --prefix build/deps three@0.180.0 esbuild@0.28.2
NODE_PATH="$PWD/build/deps/node_modules" build/deps/node_modules/.bin/esbuild tools/three-entry.js --bundle --minify --format=iife --global-name=Plant3 --target=es2020 --outfile=build/three.js
gzip -9n -c build/three.js > web/fleet/vendor/three.js.gz
make offline
```
