# Field trial and independent measurement

**Field status is open.** The repository contains software, test fixtures and a deployment template. It contains no customer authorization, operating record, physical validation result or verified saving.

## Qualification

Use a [provisioned operating database](fleet.md) with the asset's actual acquisition cadence, an enrolled gateway, separate user accounts and approved equipment IDs. Use the [bench and reference workflow](pilot.md) to import the calibrated idle and rotating measurements and the four-node HIL receipt. Qualification checks the sum of absolute error and stated uncertainty against each configured limit. The additional serial regression below communicates only with the designated isolated serial test firmware. It sends test frames, so keep it off operating machinery.

```sh
python -m lab pilot --db runs/fleet.sqlite field-test --asset P1 --reference bench-record-01 --device /dev/ttyACM0
python -m lab pilot --db runs/fleet.sqlite field-test --asset P1 --reference commissioning-02 --opc runs/gateway.json --samples 10 --queue runs/qualification.sqlite
```

Replace the examples with approved identifiers and paths. Use a dedicated qualification queue. Never forward its test observations into production. The serial command checks 1,635 responses and the inference checksum. The OPC UA command uses the [gateway configuration](../examples/pilot/gateway.json), including the expected server certificate and client credentials. It verifies device enrollment, acquires repeated encrypted readings, rejects stalled source timestamps and checks acquisition deadlines. Configure tags that update timestamps at every sampling interval. The site team must establish the instrument identity, endpoint ownership, isolation and calibration validity separately. An emulator can also reply to these commands.

The host files pending records only after successful checks. Review each receipt against the originals in **Fleet → Readiness → Evidence register**. Keep all real data, private credentials and commissioning documents outside Git.

## Run a supervised 90-day pilot

The window for each asset begins at the last acceptance time among the customer scope, instrument calibration, four-board replay, read-only gateway check, serial regression and OPC UA acquisition. Renewing a prerequisite can restart the window. The six prerequisites are a software check. Customer approval, safety review, site network approval and access controls remain the operator's responsibility.

[Deployment templates](../deployment/field) target a Linux gateway with a one-minute cadence, the repository at `/opt/neurotwin`, the Python environment at `.venv`, a dedicated `neurotwin` account and configuration under `/etc/neurotwin`. Provision the client and server certificates, site-specific `gateway.json`, collector CA and restricted `forward.env` containing DEVICE_ID, DEVICE_SECRET and COLLECTOR_URL. Use the device ID matching the gateway configuration. The collector runs separately as described in the [site instructions](fleet.md). Confirm that the configured client can read its private key. Never commit the environment file.

After a site-approved staging test, install both services and timers in the system unit directory. Validate with `systemd-analyze verify deployment/field/*`. Reload the system manager and enable the two timers on the gateway only. Collection runs at second zero and forwarding at second 20. A failed upload leaves readings queued. Monitor failed service runs, backlog and clock drift daily. Irregular sampling can leave gaps or overlapping intervals that the collector rejects. Disable both timers at the agreed stop date and retain the queue until all receipts are reconciled. The timers do not stop or renew customer authorization automatically.

The Readiness page counts complete 24-hour periods, rolling over the latest 90 days. Each day requires at least 99% interval coverage from edge records with a receipt ID, no fault flags and an interval no longer than the registered cadence. Manual entries and duplicate time do not add coverage. The pilot record needs 90 qualifying days and the reviewer rechecks the same window. The separate fleet-wide metrics still require five monitored assets. Review missed events and actual downtime against customer logs. The trial clock never advances from replaying a fixture.

## Reconcile an independent meter

Have the site approve the baseline and tariff. Record the operating comparison under **Savings**. Its reviewer must be different from the submitter. A separate assessor selects **Independent meter reconciliation** in the evidence register and provides the accepted comparison ID and a UTF-8 JSON sheet of independently aggregated meter records. The software hashes the file and checks the exact asset, UTC windows, duty band IDs, costs and tariff. The following values illustrate the format only.

```json
{
  "asset":"P1","serial":"REFERENCE-EXAMPLE",
  "start":1728000000,"intervention":1728086400,"end":1728172800,
  "tariff":6,"cost":10,"uncertainty_kwh":1,
  "bands":[{"id":"14/5/?/2","before_kwh":120,"after_kwh":96,
            "before_m3":240,"after_m3":240}]
}
```

For each matched band, expected energy equals before-period energy per cubic metre times after-period volume. The sum of absolute discrepancies in expected and observed energy must fit within the documented combined uncertainty. The lower estimate subtracts that uncertainty before valuing the difference at the agreed tariff and deducting intervention costs. Losses remain visible. A fourth account reviews the evidence. Require actual organizational independence, meter provenance and defensible uncertainty in the customer agreement. Software can check distinct accounts and consistency only. Comparison totals and reconciled values represent the same intervention and must never be added together.

## Reproduce the lifetime comparison

```sh
python -m lab pilot duration-study
python -m lab pilot duration --age 35 --peers 122 490 2537
```

The [report](../reports/duration-study.json) uses XJTU-SY recording endpoints, with equal weight per bearing and minute-by-minute predictions from minute five. The pooled geometric-mean lifetime minus elapsed age was selected after testing several baselines. It reduces leave-one-bearing-out mean absolute error from 386.59 to 346.44 minutes. Zero beyond the reference duration means the model is exhausted. It does not establish failure.

The separate interval audit uses the previous 3 training, 9 calibration and 3 test bearings. It calibrates maximum absolute error per history. All three previously examined histories fit the new interval, compared with two [previously](../reports/bearing-intervals.json). Mean width is still 40.16 hours and lower bounds are zero. These figures are exploratory. Validate on new complete machines before considering a model change. The active predictor remains unchanged.
