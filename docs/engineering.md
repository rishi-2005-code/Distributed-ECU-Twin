# NeuroTwin Industrial Intelligence | Engineering studies

## What a prospective pilot partner can see

Start with a practical question. Would recovering lost pump capacity eliminate overflow during the example storm? **No.** Under the modeled conditions, restoring Pump 2 reduces the fraction of runs with overflow from 49.71% to 23.05%. The residual exposure matters when weighing maintenance against additional storage. These are reproducible simulations with chosen inputs. An actual overflow probability, repair benefit or return on investment requires site data.

![Engineering console showing a pump recovery experiment](engineering.png)

### Four-minute walkthrough

1. From the repository root, follow [installation](../README.md#start-on-macos-or-linux) and run `make offline`. Open `build/NeuroTwin-Engineering.html` in a browser. The standalone file contains synthetic examples, stored experiment results and no site login.
2. Under **Station**, compare the two storm scenarios. Inspect the median and 5th–95th percentile inflow range against full-speed capacity. Scroll down for a paired comparison that holds starting storage and the random weather draws fixed. Switching presets also changes the preceding pump history.
3. Open **Motor & power** to inspect a separate start trace, a voltage disturbance, pressure step and insulation trend. The examples illustrate concurrent findings. They do not establish a common cause.
4. Open **Investment**. Compare deferral with a budget-constrained plan. The production loss column is already included in the discounted cost calculation. Adding it again would double count it.
5. Open **Edge & AI** for the model comparison and the deadline miss. **Pilot records** lists missing evidence. Download the evidence summary for a review meeting. It excludes site and asset names, notes, users and raw measurements. Review all exports before sharing. The separate study download can contain identifiers.

### Reproduce or import a study

```bash
make all
python -m lab works example > build/inputs.json
python -m lab works analyze build/inputs.json > build/study.json
python -m lab works hil > build/host-hil.json
python -m tools.works_study
python -m tools.check_bearing_intervals
```

The generated input is an editable schema example. Keep `origin` set to `synthetic` for exercises. Create a new object with `origin` set to `import` for externally sourced data. Include only populated sections from the table. No missing site section gets replaced by an example. The host CLI accepts files up to 32 MB. Use it for long waveform records. Keep original measurements in the approved source archive.

For a separate operating database, follow [site setup](fleet.md). The admin can preview six starter equipment lists under **Pilot records** and register three assets in one transaction. Add actual nameplates and calibrations separately. The optional local agreement records plan, expiry, reference and asset allowance. An expired or over-limit agreement stops bulk template enrollment. There is no payment collection, licence server or interruption of existing monitoring.

Engineers and administrators can attach a study for the selected machine with a source reference and a JSON file up to 500 kB. The site stores the latest report alongside an input digest and retains prior rows. Imports remain unverified. Demo databases reject these writes. A reference and digest support comparison with an original. They cannot authenticate an instrument.

| Section | Inputs and assumptions | Interpretation |
|---|---|---|
| `station` | Two pumps, fixed sampling interval, independently measured inlet, calibrated usable wet volume, head, command and measured speed fractions, downstream meter, total input kW, suction head margin inputs and vibration | Flow balance, curve scale, residuals, speed combinations, possible restriction, unaccounted water, low suction margin, sediment change and missed starts |
| `recorder` | Aligned phase-to-neutral volts, currents, bearing current in A, flux in mT, pressure in bar and per-cycle auxiliary contacts. Use whole 45–65 Hz cycles with 82–4096 samples per cycle | Cycle RMS, harmonic content through the 40th, start and contact transition intervals, dominant flux frequency and pressure steps. Probe bandwidth limits detection. The pressure screen suggests possible transients only. |
| `motor` | Interval input power, assumed efficiency, ambient temperature, measured unloaded coastdown, inertia and comparable corrected insulation tests | RC winding temperature, equivalent ageing hours, estimated shaft torque, Coulomb and viscous drag. Supply, drive and cable boundary voltages must be synchronized and normalized for the expected drive ratio. The magnetic and insulation screens need independent confirmation. |
| `life` | Current ages, comparable complete and right-censored peer histories, required service groups | Age-conditioned Kaplan–Meier curves. Each required group needs at least one surviving member. Represent a shared feeder once as its own group. Withhold the median beyond common follow-up. Unmodeled dependencies and repairs can invalidate the estimate. |
| `portfolio` | Annual INR limits, discount fraction, per-asset lost production cost per hour, expected failures, outage duration and recurring costs excluding lost production | Integer program selects deferral or one repair/replacement year per asset. Capital is paid at the start of that year. Operating losses accrue at year end. Use comparable horizons. No residual value, financing or shared-outage interactions. |
| `service` | Closed work records, stable fault and supplier IDs, cost and integer days | A repeat means the same machine and fault reopened within 30 days. The previous vendor is assessed only once a full follow-up period has elapsed. Counts are descriptive and subject to case mix. |
| `timing` | FreeRTOS or equivalent trace with release, start and completion in unwrapped microseconds per task, period and deadline | Response includes dispatch delay. Elapsed times can include preemption. Missing releases can appear as large gaps. Worst-case timing remains unproven. |
| `capture` | Approved exported EtherCAT PDO, PROFINET cyclic data or EtherNet/IP assembly payloads and PTP metadata | Decode mapped scalars from process images. No device discovery, protocol master, PLC write or clock discipline is implemented. |

### What the pump twin assumes

Each interval uses independent inlet flow plus the wet-well drawdown per hour. Account for unmeasured lines, overflow and bypass before fitting. A reference curve gives `q = sqrt(max(0, shutoff × speed² − head) / k)` at a common head. A non-negative fit estimates separate capacity scales. The first half of the sequence fits an earlier reference, the next quarter fits recent behavior, and the final quarter compares both without updating either. The console withholds forecasts when these observations cannot separate pumps, when the recent error exceeds the input tolerance or when fitted scales are implausible.

The example gives **7.68 vs 0.14 m³/h** mean absolute errors on six later intervals. The data generator uses the same curve family as the estimator. Verify with independent flow meters before relying on these results. The fixed-head comparison assumes empirical wire efficiency around the best efficiency point and omits the full distribution network. Inspect operating envelopes independently.

Each of 2,048 draws applies one lognormal rain multiplier to the event and one uniformly sampled capacity derating. Inlet flow combines base flow with area × rainfall × runoff coefficient, routing a fraction of runoff to the next hour. The storage balance limits pumped volume to available water and accumulates any spill. The recovery comparison changes only one capacity scale. Rainfall is supplied by the user. No live weather service is queried.

### How model disagreements are handled

The [comparison](../reports/works-reader.json) uses 6,400 separate synthetic training windows. It evaluates both readers on the old split and a second, more shifted split. A review flag is set when they disagree, the graph score is below 0.60 or training-leaf purity is below 0.80. These scores are uncalibrated. Retained-case accuracy must always be shown alongside coverage.

| Synthetic set | Graph correct | Second reader correct | Correct among retained | Referred |
|---|---:|---:|---:|---:|
| Original 480 | 382 | 401 | 350 / 352 | 128 |
| Additional 1,600 | 1,362 | 1,368 | 1,252 / 1,257 | 343 |

The supplied onset and single injected cause simplify this benchmark. The separate physical screens can raise multiple hypotheses. There is no validated causal identification of simultaneous faults. The [bearing comparison](../reports/bearing-intervals.json) also shows a negative result. Both intervals covered two of three held-out machines, with mean widths of 50.45 and 206.78 hours. Keep the broader alternative experimental.

For site review, use **Edge & AI → Import incident**. Supply `origin` set to `import` and a `frame` array containing eight one-minute readings before onset followed by eight observed minutes. The column order is `wet, buffer, screen, in_m3h, pump_m3h, cut_m3h, out_m3h, kw, quality, levels`. No future frames or injected fault bits belong in this input. Keep the source file at the recorded reference.

A technician proposes one primary cause. A different engineer or administrator accepts or rejects it with supporting evidence. **Evaluate candidate** fits site-specific class centroids from relative pre-event deviations and the frozen graph scores. It needs at least two causes and three distinct assets for each cause. Whole assets are held out during evaluation. Results are biased toward reviewed cases. The candidate can annotate pending cases and cannot automatically replace the operating model.

### Hardware and integration boundary

```bash
pio run -e line_hil
pio run -d firmware/h7
iverilog -g2012 -s test -o build/adc hardware/acquisition/*.v
vvp build/adc
```

Use only a separately identified, isolated serial HIL test board for `python -m lab works hil --device PORT`. Omitting the device runs the host executable. Compare the same 1,635 response frames and five batches of 2,048 inferences per target. The checksum must match. Timing includes input generation and the checksum. The hidden arrays use 24 bytes, down from 96. Total RAM uses additional space. The FPGA example is a single-clock register with a sticky overrun flag. Simulation and firmware compilation leave timing closure, board measurements, isolation and hardware qualification open.

The [profile](../examples/works/profile.json) defines trusted field offsets, units and scaling. The [sample frames](../examples/works/frames.json) demonstrate the separate capture format and are intentionally rejected by the site queue. Use a reviewed installation mapping and real current captures with `origin` set to `import`. Supply Unix nanoseconds and signed local-minus-master offsets after conversion to a common timescale. Verify endianness against the actual device mapping.

```bash
python -m lab works queue observations.json --config approved-profile.json --spool site-queue.sqlite
```

The queue checks quality, master identity, lock, offset, corrected skew, age and full tag coverage. It stores an observation locally using the existing gateway queue. No command is sent to equipment. A warranty draft similarly requires a current accepted warranty record and a closed confirmed work order. Review coverage and supporting documents manually before any external submission.

## Proposed customer trial

Agree the asset list, failure definitions, alert budget, inspection procedure, tariff, comparison period and acceptance criteria with the plant **before** collecting data. Keep the first deployment read-only. Record unavailable hours, missing measurements and all inspection outcomes, including false alarms. Compare alerts with independent work orders and report lead times, misses, false alerts per machine-month and error by duty. Report total operating exposure even if no failure occurs.

Use the [pilot record](pilot.md) for independent hardware, commercial and deployment review. Include the cost of installation, maintenance and interventions in the economic assessment. Keep modeled opportunities separate from verified outcomes. A site trial, equipment qualification and external review are still necessary before making production claims.
