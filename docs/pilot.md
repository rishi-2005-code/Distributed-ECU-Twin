# NeuroTwin Industrial Intelligence | Pilot guide

This release is a monitoring and validation prototype. It can compare telemetry, prepare maintenance work and store evidence for review. It does not operate a pump, authorize commissioning or declare compliance.

Run `make test` after [environment setup](../README.md#start-on-macos-or-linux). For the optional OPC UA client and capture driver, install `python -m pip install -r requirements-pilot.txt`. The selected DAQ also needs its platform driver and PortAudio. Install the optional packages only on a host that uses them.

## Review the demonstration

Run `python -m lab fleet demo`. At [plant operations](http://127.0.0.1:8780/fleet/) choose **Readiness** and **P-001**. **Signals & twin** compares measured and predicted channels. Inspect the estimated head, hydraulic efficiency, suspected cause and each sensor group. **Savings** shows only reviewed comparisons. **Evidence register** lists source digests, decisions and external work-order status. The offline HTML includes a read-only snapshot. Rebuild the [card examples](../reports/pilot-examples.json) with `python -m tools.pilot_examples`. They read the archived DRC and accelerated queue results and compare two artificial 24-hour windows at 10 m³/h. Changing power from 4 to 3 kW gives 24 kWh less and ₹74.40 net at ₹8.10/kWh after ₹120 cost. Increasing power to 5 kW instead gives a ₹314.40 loss. These examples are absent from the site ledger.

| Area | Available implementation | Site evidence still required |
|---|---|---|
| Automatic detection and propagation | [Change detection and storage balance](../lab/pilot/onset.py), graph ranking, scenario replay | A healthy time-aligned reference for the same duty and validated stage capacities |
| Self-supervised learning and transfer | [Masked channel regression](../lab/pilot/condition.py), local scaling and candidate model review | Independent baseline, fault labels and performance on unseen machines |
| Multimodal and unknown conditions | Motion, temperature, electrical, acoustic and image evidence, withheld verdicts, per-channel residuals and drift | Synchronized calibrated inputs, labelled faults and an agreed escalation policy |
| Remaining life | [Calibration by asset](../lab/pilot/sensing.py), measured bearing endpoint audit, [survival research](fleet-models.md) | Independent failure histories and useful coverage and width at each operating regime |
| Asset passport and twin | QR lookup, component and warranty records, serial-matched curve interpolation, energy review and cited drawing extracts | Verified serials, manufacturer curve, meter readings and approved documents |
| Acquisition and hardware | Calibrated mono waveform analysis, KiCad logic adapter, enclosure, four-node replay and reference comparison | Built units, electrical and mechanical checks, timing, EMC and calibration evidence |
| Recovery | ESP32 task watchdog, protected OTA trial, signed inventory, durable host queue | Bootloader configuration, signed image, recovery drill and supervised endurance test |
| PLC and SCADA | [Read-only OPC UA client](../lab/pilot/gateway.py), offline historian snapshots, [lab bridges](industry.md) | Approved tag list, server identity, quality metadata, site permissions and throughput checks |
| Tenant and OEM deployment | [Dedicated services](../lab/pilot/tenants.py), tenant binding, independent users and configurable operator branding | OS accounts, protected storage, TLS routing and independent backup/recovery exercises |
| Work orders and commercial case | [OAuth exchange](../lab/pilot/orders.py), matched consumption and human approval | Vendor sandbox mappings, contract, customer baseline and acceptance |
| Documentation | [Dossier](../lab/pilot/acceptance.py), current evidence, deployment inventory, review topics and journal head | Standards applicability, competent assessment, site-specific limits and formal decisions |

## Detect a change without a supplied fault time

```bash
make all
./build/line 0 480 300 9.4 0 0 > build/normal.csv
./build/line 16 480 300 9.4 0 0 > build/blockage.csv
python -m lab neuro diagnose build/blockage.csv --baseline build/normal.csv
```

The [recorded replay](../reports/pilot-diagnosis.json) first differs at minute 480. The third consecutive change arrives at 482. The diagnostic model requires eight post-onset intervals and is available at 488. The detector ignores injected fault labels. Its engineering tolerances belong to the example plant. The short forecast holds recent rates constant, subject to storage limits. A simulated restart or a change in inflow can make that forecast obsolete.

## Collect evidence on a separate site

Follow [site enrollment](fleet.md#start-with-an-empty-site). The commands below use the default database, `runs/fleet.sqlite`. Use `python -m lab pilot --db PATH …` or `python -m lab fleet --db PATH …` for a different one. Keep the training data separate. The host account controls the database and must be trusted. Keep raw evidence, keys, exports and identity material outside version control.

1. Enroll an engineer and an independent admin. Register the physical asset with its serial and expected interval in seconds. In **Readiness → Signals & twin** import a nameplate following [the example](../examples/pilot/nameplate.json). Use real values. The curve contains [flow in m³/h, head in m] pairs at rated speed. The model uses speed scaling and linear interpolation. It withholds extrapolation outside the curve or speed ratio 0.5–1.1.
2. Follow the [supervised bench procedure](../hardware/industrial/pilot-checklist.md) for the two captures, reference CSV and dry four-board receipt. Keep the independent instrument certificate. Copy [instrument.json](../examples/pilot/instrument.json) into `runs`, fill in the valid UTC epoch range, serial, approved absolute error limits and positive uncertainties in the channel units. Null placeholders deliberately fail validation.
3. Run the command below. A channel passes comparison only if absolute deviation plus uncertainty stays within its limit. The tool rejects synthetic bench data, mismatched reference rows, partial replay and changed transcripts. Passing inputs create two **pending** records. Check the actual hardware, test setup, raw data and identifiers independently. Files and digests cannot prove physical provenance.
4. Submit supporting evidence through the register. The browser computes a SHA-256 digest locally for files up to 50 MB. It sends the metadata and digest. Retain the originals for the reviewer. A drawing record uses the sheet and revision as its reference and a checked text transcription as its extract. The copilot can retrieve approved extracts, manuals and service history. It does not interpret arbitrary CAD geometry.
5. The second reviewer inspects the source, digest and findings before accepting or rejecting the record. Expired approvals cannot satisfy a check. Export a snapshot from the dashboard or generate the host dossier below. Archive the journal head independently to detect later changes.

```bash
python -m lab pilot qualify runs/idle runs/rotation --receipt runs/four.json --reference runs/reference.csv --instrument runs/instrument.json
python -m lab pilot dossier --asset LAB01 --out runs/LAB01-review.json
```

The dossier maps records to engineering review topics for ISO 17359, ISO 13374, ISO 20816, IEC 62443, ISO 27001, ISO 50001, ISO 9001, IEC 61508 and ISO 13849. It provides no certification or clause-by-clause assessment. The [gateway link](../hardware/gateway/README.md) is a passive 3.3 V interface concept with [review files](../hardware/gateway/review-files.zip). The required field isolation and protection are outside its scope. Run `make gateway-cad` for DRC, fabrication layer export and shell mesh checks.

## Instrumentation and model limits

```bash
python -m lab pilot capture runs/observation.wav --device "$DAQ_INDEX" --rate 48000 --seconds 10
python -m lab pilot vibration runs/observation.wav --reference runs/baseline.wav --scale "$MG_PER_COUNT"
python -m lab pilot life runs/predictions.csv --coverage 0.90
python -m tools.check_bearing_intervals
```

Use a calibrated accelerometer and acquisition chain with appropriate conditioning, gain and anti-alias filtering. The DAQ command accepts an explicit input index, 12–192 kHz and 1–60 seconds. Analysis checks mono 16-bit PCM, clipping, sample completeness, band RMS, spectral peak and envelope peak. A 6 dB comparison threshold is the demonstration default. Validate it for the machine and sensor mounting. Use `--asset ID --end UTC_SECONDS` with `vibration` to persist the inspection. The [other modalities](fleet.md) use `fleet sense`.

The self-supervised baseline learns each of four channels from the other three on local, accepted operating data. A model becomes active only through the existing review operation. To propose a peer transfer, use the operation below in a JSON list with `python -m lab fleet apply FILE`. Replace all example IDs and the band with actual values. Both machines need an active local model in that band and family. The receiving machine keeps its offsets and scale. The donor contributes at most half the normalized weights. Inspect the candidate before activation. Old baselines without a mask need a new local proposal.

```json
[{"op":"transfer","params":{"asset":"P1","peer":"P2","band":"15/7/5/4"}}]
```

Only inspections within the last measurement window, capped at 15 minutes, contribute to sensor agreement. Current and power count as one electrical group. Unfamiliar or overlapping signatures withhold the cause. A median shift across 12 matched samples prompts a drift review. These heuristics require site validation.

For a complete failure audit, supply CSV columns `asset,family,partition,hours,forecast_h,failure_h`. Use forecast remaining hours from a frozen model and absolute failure age in hours. Keep all records for each asset within one of `calibration` and `test`. Reserve training machines separately. Provide increasing pre-failure ages. For each family, the error score is the maximum absolute error over a machine's trace. The 90% target needs at least nine calibration machines and a separate test cohort. Report coverage, width and error together. Use a censoring-aware study for machines still operating.

The [external audit](../reports/bearing-intervals.json) uses the last recording as endpoint, a duration baseline trained on unit 1 at each speed, units 2–4 for calibration and unit 5 for test. It covered 2 of 3 test machines with a 50.45-hour mean width. The baseline missed its target. No raw vibration archive is bundled. With the [pinned XJTU-SY archive](validation.md#external-bearing-experiment), `python -m tools.check_bearing_intervals --archive PATH` fits a separate prefix-only vibration forest with the same split. That optional forest evaluation requires the archive. Keep this study separate from the synthetic benchmark.

## Connect one approved source

The [example configuration](../examples/pilot/gateway.json) uses an invalid host and illustrative tags. The client reads only named nodes using Basic256Sha256, SignAndEncrypt, a client certificate and key, and a configured server certificate. Use site-managed identities, the matching client application URI, protected keys and a read-only account. Run one read per approved interval with a site scheduler. Use aligned aggregate tags whose timestamps mark the interval end. Missing, poor-quality, stale, duplicate-field or skewed inputs are rejected.

```bash
python -m lab pilot gateway runs/gateway.json --snapshot runs/observation.json --queue runs/queue.sqlite
python -m lab pilot gateway runs/gateway.json --opc --queue runs/queue.sqlite
python -m lab fleet forward gateway-01 "$COLLECTOR_URL" --ca runs/collector.crt --queue runs/queue.sqlite
python -m tools.queue_replay
```

Choose either file or live acquisition per interval. Snapshot JSON maps each configured node string to an object such as `{"t":1780000000,"quality":"Good","value":1470}`. Supply the actual timestamp. Pair the device first and provide its secret to the protected forwarder prompt. The TLS collector accepts a seven-day queue by default. A site-approved `FLEET_QUEUE_DAYS=31` allows a 30-day backlog and one day for catch-up. Drain oldest first in batches of up to 1,000. The byte estimate excludes database overhead. Monitor free space, clock drift and write endurance.

The [accelerated replay](../reports/queue-replay.json) exercises 43,200 synthetic intervals on local disk with a simulated transport and memory receiver. One queue reopen and six lost acknowledgements produced no missing or duplicate rows. It does not test calendar endurance, actual network outages or power interruption. The wireless recorder's in-memory queue is separate.

The dry line board supervises the serial worker and voter with the ESP32 task watchdog. Wireless update trials require secure boot, rollback support and an authenticated offer matching the stored target and digest. Flagged telemetry cannot confirm an image. Check the owner-provisioned bootloader, power interruption behavior and rollback on isolated hardware. Do not use demonstrations to authorize a field update.

## Separate deployments and ERP

```bash
python -m lab pilot tenants examples/pilot/tenants.json --out build/isolated-sites
python -m lab pilot erp runs/erp.json 1 --status
```

Each generated unit has a different user, state directory, origin and loopback port. Generation installs nothing. Provision the named OS users and groups, application and virtual environment at `/opt/neurotwin`, private state directories and separate HTTPS hosts before starting services. Run enrollment, backup and recovery under the matching service account with `NT_TENANT` set to its slug. Set `NT_BRAND` and `NT_ACCENT` for the operator header and accent. Each installation has separate users, sessions and evidence. A site filter within a database is for navigation. Do not share a database between customers.

The [ERP example](../examples/pilot/erp.json) targets a customer-controlled HTTPS adapter. Configure `NT_CLIENT_ID` and `NT_CLIENT_SECRET` through the site secret manager. The provider must match the scheduled queued order. The explicit `--send` option posts the order with an idempotency key. Review ambiguous responses before retrying. The separate `--status` action requests the recorded reference. Return JSON containing that `reference`, an integer UTC `updated` time and one of `Open`, `Assigned`, `In progress`, `Completed` or `Cancelled`. An external completion never verifies mechanical recovery. Validate each customer's SAP, Maximo, Dynamics, Oracle or ERPNext field mapping in its sandbox.

## Decide whether to extend a trial

[Check the observation window and independent meter evidence](field.md) before closing the pilot.

Agree a 90-day observation period with the site, preferably on 5–10 comparable pumps. Define independent failure adjudication, alert windows, downtime logs, meter ownership, costs and inspection responsibility before starting. A pilot entry records missed events and downtime. A reviewed snapshot remains current for 30 days. Rates cover the database. Use one installation per pilot cohort. Review the valid interval coverage and site inventory alongside the rates.

The proposed goals are at least 99% valid intervals, 99.5% availability, 90% precision and recall, at most 0.5 false alerts per asset-month, positive net savings and payback under 18 months. The dashboard withholds rates without the relevant evidence. An empty alarm log cannot establish precision or recall. Availability depends on the submitted downtime log.

The savings form compares equal windows of 1–90 complete days around the intervention. It matches speed, load, ambient and head bands and calculates expected energy from earlier kWh per m³ times subsequent volume. Each window needs at least 80% matched running time. Use the approved tariff and include all intervention costs. The ledger keeps adverse outcomes, rejects overlapping claims and checks the calculation again at approval. Payback extrapolates the observed gross rate over 30-day months. It is an estimate. Reconcile the result with the customer's meter and production records before making a commercial claim.
