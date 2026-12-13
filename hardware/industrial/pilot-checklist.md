# Physical evidence for a supervised pilot

[Plant demo](../../docs/plant.md) · [6 V recorder design](../bench/README.md) · [Controller HIL](../../docs/hardware.md) · [Initial evidence inventory](../../reports/plant-readiness.json)

The treatment line uses simulated water and load signals. The separate 6 V recorder measures a small laboratory motor. Neither exercise qualifies an industrial pump, cutter, vehicle or safety system. Keep these experiments isolated from operating machinery. No live site, motor or board measurements are included in the example inventory.

## Record dry HIL replies

Use the existing lab setup and a supervised test station. Record the commit, firmware image hashes, board identities, operator, date and serial port mapping in the test record. Keep all actuators disconnected. Verify the isolated `line_hil` role on each board. Never point a replay client at an unknown serial device.

```sh
make all
pio run -e line_hil
python -m lab plant-review
python -m lab plant --mask 16 --devices "$COMBINED" --receipt runs/single.json
python -m lab plant --mask 5 --devices "$PUMP_A" "$PUMP_B" "$CUTTER_A" "$CUTTER_B" --receipt runs/four.json --trace runs/line.csv
python -m lab plant-review --receipt runs/four.json
```

Set the quoted variables to the verified local device names. One combined board supplies 1,440 replies. Four addressed boards provide 5,760 replies in pump A, pump B, cutter A and cutter B order. The host requires a matching firmware identifier and checks every returned minute, address, demand bit and alarm. A mismatch or timeout aborts the run. Each successful run can write a new receipt with a SHA-256 digest of the normalized request and reply stream.

`plant-review` regenerates the scenario using the currently built native model and compares the expected transcript with the receipt. An unsigned digest cannot authenticate a physical device or prevent someone from fabricating a matching record. Keep independent observation logs. The replay checks logic and serial framing. Measure wall-clock timing and CAN behavior separately with the [existing CAN procedure](../../docs/hardware.md).

## Compare the laboratory recorder with reference instruments

Use the [6 V bench commissioning procedure](../bench/README.md) and the responsible lab supervisor's authorization before obtaining captures. Set `RECORDER` to the verified recorder port. Use a distinct folder for each observation. The following commands only read the recorder. Record the actual operating-hour counter separately and supply `--hours` when known.

```sh
python -m lab bench capture --asset LAB01 --device "$RECORDER" --mode idle --seconds 30 --out runs/idle
python -m lab bench capture --asset LAB01 --device "$RECORDER" --mode rotation --seconds 30 --out runs/rotation
python -m lab plant-review runs/idle runs/rotation --receipt runs/four.json
```

For each interval, preserve independent instrument readings, calibration dates, uncertainty, acquisition method and environmental conditions. Create `runs/reference.csv` with this exact header.

```csv
raw_sha256,median_rpm,temp_c,bus_v,bus_a,vibration_mg
```

Key each row with the `raw_sha256` from the matching `session.json`. Match the same time window and statistic, including the vibration bandwidth. Leave the reference file out until a complete independent comparison is available. Do not copy measurements from the recorder into the reference columns.

```sh
python -m lab plant-review runs/idle runs/rotation --receipt runs/four.json --reference runs/reference.csv
```

The review repeats the recorder audit, checks integrity and timing, rejects duplicate or synthetic logs and shows measured minus reference values. File provenance is operator supplied. A supervisor must evaluate deviations against the documented measurement uncertainty and application limits.

## Plan a monitored trial

- [ ] Record the hardware and software identifiers, review the bench design and document site authorization.
- [ ] Save the dry HIL results and the recorder comparisons separately. Retain the raw data and all failed trials.
- [ ] Register the bench asset in a separate site database. Import with `python -m lab fleet import bench runs/rotation` after auditing it.
- [ ] Establish baselines at matched loads and document uncertainty. Independently label every investigated finding, false alarm and missed event. Hold entire machines out of model evaluation.
- [ ] Compare actual loss, energy and OEE with an agreed baseline over comparable operating hours. Keep estimated exposure separate from verified benefits.
- [ ] Review authentication, offline conflicts, restoration, data retention and access revocation. Maintain operator authority over maintenance and all independent protection.
- [ ] Obtain an independent engineering decision before considering an operational pilot. An empty missing-evidence list has no approval authority.
