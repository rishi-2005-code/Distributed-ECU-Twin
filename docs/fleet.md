# Plant operations

[Plant twin and scheduling](plant.md) · [Start the lab](../README.md#start-on-macos-or-linux) · [Recorder and gateway](../hardware/industrial/README.md) · [Power and lifetime analysis](fleet-models.md) · [Verification](assurance.md)

A maintenance team can register pumps, motors and fans, collect observations, compare like operating points, review an alert, schedule work and verify recovery. All commands below run from the repository root in the Python environment from the README. The software has no control channel to the motor.

## Try a complete incident

```bash
python -m lab fleet demo
```

Open [the fleet workspace](http://127.0.0.1:8780/fleet/). The same demo is available through **Fleet ↗** in `make demo`. Each process creates its own in-memory training database. Restart to reset it. The 18 machines, task history, prices, emission factors and service notes in this exercise are examples. The layout is a schematic with projected 3D machine geometry. Drag to orbit, zoom or select a machine. The drawing follows the current page of the register.

1. Select **P-001** and **Investigate**. Look at the vibration change, bearing envelope contribution, energy intensity and uncertainty about remaining life. Try a lower speed in the what-if form and inspect the delivered volume. Use the pump planner to hold delivery volume fixed.
2. Ask **Which five assets need inspection?** Then ask about bearing repairs. Read the supporting references. Review **M-005** separately to see how an invalid sensor blocks an equipment diagnosis.
3. Open **Work orders**, select **#1**, log a confirmed inspection, then approve the repair and assign a training username. Verify the part reservation and scheduled window. Prepare an ERP order. Inspect its JSON under **Parts & ERP**. The demo cannot send it.
4. Log repair notes and cost. Checking recovery now should fail. Choose **Simulate recovery** and **Check recovery**. The three new observations close the order. This button exists only in training mode. Refresh **Pilot & devices** to review the results.
5. Try the sensor job on **M-005**. Its site initially lacks a SENSOR part. Receive stock at the correct site and reserve it. Check that another technician booking cannot overlap this one.

For a read-only presentation use `make offline` and open `build/NeuroTwin-Industrial-Intelligence-Bench.html`. Fleet opens in a new tab. Static QR codes contain asset identifiers. Data entry, scenario calculations, model changes, the copilot and external calls need the local service.

## Start with an empty site

The demo and site services use the same default port. Stop the demo first or change the site port with `--port`. Run under a dedicated local OS account on a protected disk.

```bash
python -m lab fleet user supervisor admin
python -m lab fleet user planner engineer
python -m lab fleet user field01 technician
python -m lab fleet user analyst viewer
python -m lab fleet serve
```

Use a unique 14–512 character passphrase at each hidden prompt. Enrol the returned private TOTP seed in the intended user's authenticator, then clear the terminal history of displayed secrets. Keep the host clock synchronized. Sign in at [the local console](http://127.0.0.1:8780/fleet/) with the current six-digit code. A used 30-second code cannot be reused. Sessions expire after 30 minutes. The interface binds to loopback and checks Host and Origin. Do not forward it directly to the internet. An operator with local shell access to the site account has administrative access.

| Role | Permitted operations |
|---|---|
| Viewer | Read all sites, inspect passports, audit log and delivery queue, compare scenarios, query references, export approved local model statistics |
| Technician | Viewer access, inspections, assigned repairs and verification |
| Engineer | Technician access, asset registration and observations, model approval, stock, scheduling, approval, dismissal, reference management and outbox preparation or reconciliation |
| Administrator | All console operations including device revocation via the API |
| Trusted host | User management, encrypted backup and restore, recorder provisioning, release approval and explicitly authorized external delivery |

Each database is one trust boundary. Site filters organize records. Use separate OS accounts and databases for different security domains. For example `python -m lab fleet --db runs/lab-b.sqlite serve --port 8781` uses a second database after its users have been enrolled there. The unencrypted working database contains TOTP seeds and recorder secrets. Keep the database, journals, disk queues and exports protected and out of source control. Use `python -m lab fleet revoke field01` to remove a login and its sessions.

## Register and collect

Choose **Register asset**. Supply a unique ID, family, site, line, name, type, serial number and installation date. Choose a family with comparable machines and service conditions. Use `pump` for the hydraulic planner. Set the expected interval in seconds, a criticality of 1 to 5 and optional economics. Leave unknown costs blank. Set `FLEET_PASSPORT_URL` to a trusted, approved HTTPS front end for network QR use. The default points to localhost, which is only usable on the console machine. The QR holds an ID, never an access token.

Choose **Log reading** on a machine passport for manual entry. For bulk registration, edit a copy of the [example](../examples/fleet/registration.json) and use a separate database for rehearsal.

```bash
python -m lab fleet --db runs/rehearsal.sqlite apply examples/fleet/registration.json
```

The trusted host accepts a JSON list of `{"op": "...", "params": {...}}` records. Each operation commits separately. If one fails, correct it and resume from the failed record. The console posts the same single-operation object to `/fleet/api` with JSON content type, `X-Fleet: 1` and a session bearer token. The [dispatcher](../lab/fleet/store.py) lists field names and role checks.

| Data path | Command or operation |
|---|---|
| Audited serial session from the [low-voltage bench](hardware.md) | `python -m lab fleet import bench runs/capture-01`. Register the matching ID first. Demonstration captures are rejected. |
| Gateway CSV | `python -m lab fleet import gateway runs/gateway.csv --asset PU1 --end "$END_UTC"`. Use the existing gateway header and field definitions in [data.py](../lab/data.py). |
| Fast vibration and current CSV | `python -m lab fleet import waveform runs/burst.csv --asset PU1 --end "$END_UTC" --temp-c "$CASE_C" --kw "$ACTIVE_KW" --mains 50`. Use the matching interval's temperature and real power. |
| Six synchronized voltage and current channels | [Meter and import commands](fleet-models.md#metering) |
| Wi-Fi, queued gateway or RS-485 input | [Collector, RTU register map and setup](../hardware/industrial/README.md) |
| Independent family histories | `{"op":"cohort","params":{"histories":[{"id":"prior-001","family":"P4","hours":2500,"failed":false}]}}`. Replace the example with adjudicated histories. Include surviving units at last observation. |

`END_UTC` is the end timestamp in whole Unix seconds. Use one source per interval. Imported files other than audited bench sessions depend on operator-provided provenance. The importer cannot detect a simulation disguised as a field file. Keep simulation exports out of site databases.

An `ingest` operation takes `asset`, `t` and `reading`. Required fields are `seconds`, `rpm`, `temp_c`, `vibration_mg`, `amps` and `kw`. Optional fields include `hours` for accumulated operating time, `ambient_c`, `load_pct`, `flow_m3h`, `head_m`, `output_units` for interval production, `flags` and the [meter and vibration channels](../lab/fleet/analysis.py). Data must be finite, in range, strictly ordered and non-overlapping. Create a new identifier for a replacement machine or counter reset. The historical readings remain available in the old passport. Site observations expire after three expected intervals, with a one-hour default interval when unset. Setting `expected_seconds` enables the background communication watchdog in the running site service or collector. It creates a separate communication review after three missed intervals, including when a newly registered device has never reported. It closes after three timely observations. Use **Refresh** for the latest site view.

## Review and verify

- Fault flags, contradictory power measurements and specific frozen or silent channels trigger a sensor review. Two nearby anomalous intervals indicating the same part trigger an equipment review. Different causes may have simultaneous jobs on one machine. Repeated findings of the same cause share one open job.
- An engineer can dismiss a finding with a reason or approve a confirmed inspection. Assignment on a site requires an enrolled technician, engineer or administrator. An approval reserves a unit when required. If no unit is available, the order waits. Reserving delayed stock rechecks availability. **Service window** sets a site's daily UTC start hour. The scheduler checks up to 60 days for technician conflicts. The default is 02:00 UTC. A scheduled slot still requires the site’s work authorization procedure.
- Only the assigned site user can record the repair. **Check recovery** requires the last three complete intervals to start after the recorded repair and previous observation, with the same operating band as the incident. All three must be Normal. For a file-based inspection, a [fresh recording with the same reference](plant.md#file-based-inspections) replaces the three telemetry intervals. A failed check reopens review and preserves the original confirmed incident. The system never resets protection.
- The reorder estimate combines the last 90 days of recorded part use, lead time, reserve stock, waiting orders and available units. No purchases are placed.
- **Twin & copilot** searches machine manuals, inspection and repair notes, and service cards. It also answers supported fleet ranking and consumption questions from records. Add short references under **Add reference**. Use `FLEET_OLLAMA=qwen2.5:1.5b python -m lab fleet serve` only with an installed local tag. The optional model can select a retrieved sentence. If inference fails, retrieval still works. See [prior controlled experiments](validation.md) for their separate scope. A retrieved passage can be inaccurate. Consult the approved maintenance procedure.

## External systems

**Prepare ERP order** puts a scheduled job into a local outbox. One row per job and provider is allowed. Review its preview before any delivery. [Example mappings](../examples/fleet/erp.json) deliberately use non-routable example destinations. Replace them outside the repository with a site-approved sandbox URL and validated metadata.

| Provider | Payload template | Check with the site administrator |
|---|---|---|
| [IBM Maximo](https://www.ibm.com/support/pages/how-create-work-order-inspection-form-using-api) | Work order | Object structure, work type, site and asset identifiers |
| [SAP S/4HANA](https://help.sap.com/docs/SAP_S4HANA_CLOUD/f9ba73d1b8c543c2bd2ba1666271af86/ae5d2dfd196945199dc3f2562b3a5e63.html) | Maintenance notification | Notification type, equipment mapping, CSRF and session requirements |
| [Dynamics 365 Field Service](https://learn.microsoft.com/en-us/dynamics365/field-service/developer/reference/entities/msdyn_workorder) | Work order | Account and work-order type bindings, tenant endpoint |
| [Oracle Fusion](https://docs.oracle.com/en/cloud/saas/supply-chain-and-manufacturing/26a/fasrp/api-maintenance-maintenance-work-orders.html) | Maintenance work order | Organization, asset, dates, order type and API version |
| [ERPNext](https://docs.frappe.io/erpnext/asset-repair) | Asset Repair | DocType, actual failure date, status, asset and company identifiers |

```bash
python -m lab fleet dispatch 1 examples/fleet/erp.json
```

Replace 1 with an outbox ID. Preview prints the merged JSON only. Site-wide `fields` override generated fields and per-asset `assets` values override both. Delivery requires `--send` on the trusted host, a configured HTTPS endpoint, a scheduled site job and an authorization value supplied via hidden prompt or `ERP_AUTH`. The client posts JSON once, includes an idempotency key and looks for an external reference. It does not handle tenant OAuth refresh, multi-step CSRF negotiation or two-way order synchronization. Use a site integration gateway where needed.

On timeout, ambiguous response or process interruption after dispatch starts, the request remains **Unconfirmed**. Search the receiving system before retrying. Use `{"op":"reconcile","params":{"id":1,"reference":"external-order-number"}}` with the actual reference. Only after confirming absence may the operator use `CONFIRMED_ABSENT` as the reference to requeue. The tests use a simulated receiver. No live tenant has been verified.

## Security and recovery

```bash
python -m lab fleet backup runs/site-backup.enc
python -m lab fleet --db runs/restored.sqlite restore runs/site-backup.enc
```

Stop writers for a consistent recovery point. Use a separate protected passphrase. Encrypted snapshots use scrypt and AES-GCM. Restoration requires a fresh path, verifies SQLite integrity and the journal, clears sessions, disables devices, suspends releases and marks queued orders for reconciliation. Verify users, check external receipts and re-pair devices before reopening collection. Keep an independently dated copy of journal heads and backups. The hash chain can disclose a changed entry but a privileged database owner could rewrite the chain. It is not an immutable audit service.

Keep the operator host separate from the collector network. Restrict data flows by site policy. Review [NIST SP 800-82 Rev. 3](https://csrc.nist.gov/pubs/sp/800/82/r3/final) with the plant team. Require independent safety and security review before a powered pilot. This software has no safety or cybersecurity certification.
