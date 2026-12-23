# Motor and pump workbench

[Hardware](../hardware/pump/README.md) · [Fleet installation](fleet.md) · [OEM API](oem-v1.yaml) · [Measured comparison](../reports/pump-cycles.json)

## First experiment

With the base dependencies installed, run `make offline` and open `build/NeuroTwin-Pump-Twin.html`. The same workspace is available under **Fleet → Pump twin** in the running demo. No remote assets are required.

1. Compare **Healthy** with **Restriction** at 100% speed. Choose **Replay** to follow the first 30 minutes. The reference flow falls while head rises. The motor casing responds more slowly. Plots and gauge follow the playhead. The diagnostic assessment refers to the last sample.
2. Drag to orbit, use **Explode** to separate the impeller and inlet, then **Reset**. The gauge spans 0–10 m. Rotation is slowed for inspection. Browsers without WebGL show an elevation. Speed and fault choices select precomputed runs. No physical outputs are sent.
3. Choose **Combined** at 85%. Compare the flow meter to drive-only inference. The extra drag confounds the power curve. Under **Bearing drag**, power exceeds the map and the estimate is withheld.
4. Open **Diagnosis & life**. The parameter study is distinct from the external oil rig benchmark. **Maintenance** shows a separate stock-constrained scheduling example. The demo has no site enrollment or pilot credit.

![Interactive pump view](pump-twin.png)

## P1 bench data

The [P1 board and reference procedure](../hardware/pump/README.md) describe the six channels. `make water-review` needs KiCad 10 CLI and OpenSCAD. It writes a design review archive with DRC, bare-board STEP, plate STL, BOM, placement, drill and Gerber files. Check all mechanical and electrical assumptions before fabrication.

```sh
make build/water_capture
./build/water_capture > build/fixture.p1
python -m lab water qualify build/fixture.p1 hardware/pump/profile.json
python -m lab water example > build/pump-example.json
python -m lab water study build/pump-example.json
```

The example uses synthetic values. For an imported study, supply a JSON object with `origin` set to `import` and a `pump_twin` object containing the following fields. Use site measurements and engineering parameters throughout. Do not relabel the example as an observation.

|Field|Required quantities|
|---|---|
|`measurement` and `baseline`|`rpm`, electrical `kw`, `head_m`, `flow_m3h`, `vibration_mg`, `case_c` and optionally `cooling_mps`. Use the same speed, fluid and duty.|
|`calibration`|`rated_rpm`, `idle_kw`, healthy flow `healthy_m3h` at rated speed, `min_speed` and `max_speed` as fractions, `power_error_kw` and `map`. Each map entry contains rpm, kW and m³/h with the same field names as above. Use at least three points ordered by increasing reduced power and flow.|
|`life.spec` (optional)|Bearing type `ball` or `roller`, dynamic rating `dynamic_rating_n`, insulation reference `ref_c` and `insulation_hours`, initial fractions `bearing_used` and `winding_used`, uncertainty bounds `load_error_pct` and `winding_error_c` and `horizon_h`.|
|`life.history` and `life.future`|Ordered blocks of `hours`, `rpm`, equivalent bearing `load_n` and `winding_c`. Supply an engineering load and winding model or independent measurements. Case temperature alone does not establish winding temperature. Omit the entire `life` object if unavailable.|

For P1, replace `measurement` from a passing, non-stationary window. Use a profile copied from the hardware guide with calibrated values. The site submission additionally requires `asset`, `reference` (traceable reference log), `valid_from`, `captured_utc` (first sample) and `expires` in Unix seconds. Keep the approved instrument certificate, both original logs and profile available to the reviewer.

```sh
python -m lab water from-bench build/run.p1 profile-site.json parameters-site.json --window 1 > build/study-site.json
python -m lab water submit build/run.p1 profile-site.json --db runs/fleet.sqlite --asset P-001
```

Use **Field trial → Attach study** to view the imported study. **Readiness → Evidence register** separately records the pending P1 reference check. The bundled fixture is excluded. The digest binds the submitted bytes, but a human reviewer must verify provenance and calibration. No bench upload adds operational time, closes a work order or verifies cost savings.

## Model boundaries

- The 15 synthetic cases solve pump head `H = 7 (1 − 0.55 wear) u² − 3 (Q/1.2)²` against system head `H = 4 (1 + 2.6 restriction) (Q/1.2)²`. Here `u` is the speed ratio, `Q` is m³/h and `H` is m. Shaft power and speed yield torque. The thermal RC model uses a 410 s time constant, 1.55 K/W resistance and 25 °C ambient. The illustrative load and winding offsets are explicit in [twin.py](../lab/water/twin.py).
- The [affinity approximation](https://www.ksb.com/en-global/centrifugal-pump-lexicon/article/pump-affinity-laws-1117584) interpolates reduced flow `Q/u` from `(kW − idle)/u³`. To run without the flow meter use `python -m lab water estimate calibration.json 2900 0.035` with just the calibration object. The range propagates meter tolerance only. A 15% departure at matched duty is a screening threshold. A different valve position, process or mechanical loss can confound it.
- The multimodal rules compare electrical, hydraulic, vibration and thermal channels. They withhold speed-mismatched or physically inconsistent points. A single unexplained residual stays unresolved. The cutoffs in [model.py](../lab/water/model.py) are lab assumptions. Validate alert rate, missed events and timing before relying on them.
- Bearing exposure sums `60 × rpm × hours / 10⁶ × (load / rating)^p` with `p = 3` for balls and `10/3` for rollers. The winding model sums `hours × 2^((winding − ref)/10) / insulation_hours`. Past damage and initial fractions reduce the budget. Repeating future duty gives the first exhaustion time. A null estimate is beyond the reporting horizon. The 2,000 draws apply independent uniform load and winding offsets, shared across each history and projection. Percentiles describe sensitivity to these assumptions. They carry no guarantee of prediction coverage. See [SKF basic rating life](https://cdn.skfmediahub.skf.com/api/public/0901d196802809de/pdf_preview_medium/0901d196802809de_pdf_preview_medium.pdf#page=91) and [DOE motor sourcebook](https://www.energy.gov/sites/prod/files/2014/04/f15/amo_motors_sourcebook_web.pdf#page=29).

## Measured stress test

[UCI 447](https://doi.org/10.24432/C5CW21), Helwig, Pignanelli and Schütze (2015), is licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We derive 30 phase means, within-phase standard deviations and successive mean differences per channel for each of 2,205 one-minute oil hydraulic cycles. Extra Trees models hold out one cooler setting at a time. The combined leakage model adds flow, pressure, temperature and vibration to motor power. The flow regressor uses only electrical input. No held-out flow enters its inputs.

|Measure|Power only|Comparator|
|---|---:|---:|
|Three-class leakage macro F1|0.2451|0.7496 with five signals|
|Mean absolute flow error, L/min|0.4470|0.4649 with training median|

Power alone performed poorly at isolating leakage. The power-only flow error rose to 1.1318 L/min on the 3% cooler holdout. See [per-fold scores and confusion matrices](../reports/pump-cycles.json). Reproduce with `python -m lab water cycles build/uci.zip` using the [original archive](https://archive.ics.uci.edu/static/public/447/condition+monitoring+of+hydraulic+systems.zip). Optional `--watts cycle.json` fits the full archive and reads 6,000 power samples at 100 Hz for exploration on that apparatus. This dataset cannot establish P1 accuracy or remaining life.

## Deployment and review

1. Provision an isolated database, sign-in and roles as described in the [fleet guide](fleet.md). In **Access**, an administrator sets an expiry and nondecreasing minimum version on a paired wireless device. Previously paired devices show as unmanaged until enrolled. A hold blocks signed telemetry and update fetches even after key rotation. An engineer or administrator can quarantine a device. A different administrator must clear it. Provision the new firmware before raising the floor. Recovery may require local servicing. The USB-only P1 has no remote update path.
2. Use the [tenant deployment](pilot.md) and an active agreement with enough seats. Under **Access**, map one client and site to explicit asset IDs and external aliases. Save the one-time token in the OEM credential store. Reissuing the same client replaces that token. Revoke unused grants. Serve only through the authorized HTTPS endpoint. Provide the bearer token to `GET /fleet/oem/v1/equipment?limit=20` in the Authorization header. Continue with `after` set to the preceding `next` alias until null. The [OpenAPI contract](oem-v1.yaml) excludes raw readings, device secrets and internal asset IDs. Each request returns the current status. No partner is contacted automatically.
3. Under **Field trial**, confirm the evaluator's identity outside the application. Register their raw Ed25519 public key as 64 hex digits and their organization ID before trial observations. Enrollment is fixed per asset. The evaluator keeps the private key. Follow the [90-day pilot process](pilot.md) and agree acceptance criteria with the customer. Keep primary logs available. An accepted P1 check predating the observation window is included when available. A null bench field indicates no such proof. Only reconciled, in-window meter comparisons are included. An empty array provides no savings evidence.
4. An administrator exports a packet after the trial record is accepted. The evaluator verifies the identity, raw records, scope, sample digest and calculations independently. If the evaluator agrees, use `python -m lab water attest review.json --private evaluator.pem > opinion.json` on their own secure workstation with a dedicated access-restricted Ed25519 PEM. Never share that file or reuse firmware keys. Paste only the signed opinion into **Verify & record**. The site rebuilds the packet and verifies the signature. Evidence changes invalidate the receipt. A signature demonstrates key possession. Independence, identity, savings and acceptance still require external checks.
5. **Maintenance** optimizes confirmed Review jobs over user-supplied nonoverlapping UTC windows. Each crew entry names a registered technician, engineer or administrator and the allowed equipment families. Review skills and authorizations before submitting. One slot per person and line, concurrent capacity, scheduled work, cost and unreserved stock constrain a binary optimization that prioritizes squared criticality and then favors earlier, lower-cost options. Review all omissions. An engineer or administrator approves a current proposal. Booking re-solves inside the database transaction and rejects stale proposals. Repair and recovery remain separate actions. No output issues an equipment command.

The package and CI set `ORT_DISABLE_TELEMETRY=1` before optional ONNX Runtime initialization. Keep that environment variable set before starting a host that imports ONNX Runtime first. See [the runtime privacy documentation](https://github.com/microsoft/onnxruntime/blob/main/docs/Privacy.md#disabling-telemetry). For an isolated deployment confirm network policy and egress with the site owner.

For operational security planning, review [NIST SP 800-82 Rev. 3](https://nvlpubs.nist.gov/nistpubs/SpecialPublications/NIST.SP.800-82r3.pdf) with the site owner. No certification, live customer deployment or independently observed field result is claimed here.
