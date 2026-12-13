# Interpreting fleet analytics

[Operations guide](fleet.md) · [Implementation](../lab/fleet/analysis.py) · [Raw benchmark](../reports/fleet-models.json)

## Sensor quality and adaptation

A nonzero recorder mask, power with no current, silent accelerometer during rotation, contradictory kVA, kW and power factor, or specific frozen channels during large power changes can trigger **Check sensor**. The service excludes these intervals from energy totals and withholds equipment risk. Those checks cover a limited set of failure modes. Sensor drift and installation errors can go undetected.

The fleet baseline groups speed in 100 rpm increments, load in 10 percentage points, ambient in 5 °C and head in 5 m. Missing values get separate bins. Each group tracks vibration RMS, case temperature rise, current and input power. With no ambient channel it uses absolute case temperature. The motor simulator's [parameter tracking filters](../lab/adaptive.py) remain available separately.

- On a site, six consecutive Learning records in one group create a candidate. A further 30 consecutive Normal readings under one version can create a replacement candidate. Review sensor validity, load and maintenance records before selecting **Activate**. A fault present at commissioning could otherwise become the baseline.
- **Fit candidate** selects up to 60 Normal or Learning readings from the latest 500 observations at the current operating point. **Restore** reactivates an archived version for its group. Changes apply to future observations. Previously reported condition results keep their original version IDs.
- When a new band lacks a model, an approved nearby band can flag severe anomalies. The screen adjusts current and power for load and widens the allowed variation with distance. A benign result remains Learning. A flagged reading cannot establish the new baseline. Review the [transfer and drift heuristics](../lab/fleet/reliability.py) before using them with different machines.
- The detector compares positive deviations to the larger of the baseline standard deviation and a channel floor. It also uses available current imbalance, shaft vibration, envelope peaks and rotor sidebands. The largest evidence value determines the health index and the Inspect and Urgent boundaries at 3 and 6. The [weights and thresholds](../lab/fleet/analysis.py) are engineering heuristics. Per-feature terms add to each cause score. They rank hypotheses for inspection and cannot establish causality or the probability of a specific defect.

### Share a candidate across sites

From each site export an active local version with `{"op":"export","params":{"asset":"PU1","version":1}}` using `fleet apply`. Take the single returned object from each list. Combine the objects in a `sites` array and submit `pool` with the target `asset` and that array. The receiver requires at least two distinct sites with the same family and operating band. It merges sample counts, means and variances, including between-site variation. Review and confirm the new version like a local candidate. [The integration example](../tests/test_fleet.py) demonstrates pooling and rollback.

Only sufficient statistics move between sites. This is federated statistical aggregation. It provides neither secure aggregation nor differential privacy. Check site identities, sensor calibration, consent and distributions before sharing. Never merge overlapping populations or accept untrusted updates.

## Failure risk and cost

The operator model uses the family's failure ages and last-observed ages of surviving machines. At a given operating age it estimates conditional survival with Kaplan–Meier. Each recorded failure reduces the survival estimate by its share of the machines still at risk. Censored machines leave the risk set at their last follow-up. Results depend on independent censoring and representative histories.

- Risk windows are **24, 168, 720 and 2,160 operating hours**. Calendar time depends on duty cycle. A family with fewer than ten survivors at the current age yields no prediction. At a horizon at least five must remain, except when estimated survival has reached zero. The median is withheld when survival has not reached 50% with sufficient support.
- For a condition-matched estimate, include both `at_hours` and `condition` in each historical outcome. For example, `{"id":"unit-18","family":"P4","at_hours":1000,"condition":"Inspect","hours":1510,"failed":true}` means inspection at 1,000 hours and failure 510 hours later. Use one representative landmark per independent history. Record it before the outcome and without looking ahead.
- The service selects histories still under observation at the current age with the same family and condition (Normal, Inspect or Urgent) observed within the preceding 250 hours. With fewer than ten matches it uses separately supplied family histories without landmarks. The passport identifies the basis. Stale or flagged measurements withhold the estimate. The [generated examples](plant.md#inspect-a-machine) demonstrate the method. Site accuracy requires independent outcomes and calibration checks.
- Outage loss equals estimated repair cost plus interruption hours times loss per hour. Exposure multiplies outage loss by the estimated 720-hour risk. This is an estimate using configured assumptions. Only independently verified benefits belong in the pilot return calculation.

## Metering

The meter reads a CSV headed `s,va,vb,vc,ia,ib,ic` with seconds, simultaneous phase-to-neutral volts and amperes. Use calibrated data exported by an appropriate isolated measurement system. The low-voltage ESP32 recorder does not measure these six channels. Use a uniform integral cycle window with at least ten cycles and more than 80 samples per cycle. Waveforms with drift, spectral leakage, missing fundamental tones or reverse power require separate review.

```bash
python -m lab fleet meter runs/three-phase.csv --mains 50
python -m lab fleet import power runs/three-phase.csv --mains 50 --asset PU1 --end "$END_UTC" --rpm "$RPM" --temp-c "$CASE_C" --vibration-mg "$VIB_MG"
```

The import fields must come from the same interval. Choose either the power, vibration or gateway import for a given interval. To combine evidence, merge synchronized channel features upstream and submit one `ingest` record. The [meter test](../tests/test_meter.py) constructs a known 2.76 kW, 2.07 kVAr load with a 10% fifth-harmonic current component.

| Quantity | Calculation and scope |
|---|---|
| Active, apparent and reactive power | Mean of summed instantaneous phase products, sum of phase RMS VA and the imaginary part of the summed fundamental complex powers. Lagging reactive power is positive. |
| Power factor and THD | Total real power divided by arithmetic apparent power. Highest phase RMS harmonic ratio for orders 2 through 40. |
| Imbalance | Maximum phase RMS deviation divided by mean phase RMS. This differs from symmetrical-component unbalance. |
| Energy, cost and emissions | Integral of interval mean kW times duration in hours for records ending in the trailing 30 days relative to each asset's latest sample. Multiply by the supplied ₹/kWh and kg CO₂e/kWh factors. Gaps are left unfilled. |
| Productivity | kWh per measured output unit or per m³ over matched intervals. Wire-to-water efficiency divides ideal hydraulic work by electrical input for matched head and flow observations. Above-target cost uses the configured kWh/m³ reference. |
| What-if | Constant-efficiency affinity approximation for pumps with negligible static lift. Other motor inputs scale linearly with speed and load. The temperature proxy assumes fixed cooling and quadratic losses. |
| Pump duty planner | At fixed volume, enumerate whole percentage speeds up to the measured speed. Reject insufficient head, available hours or peak kW. Allocate partial hours to the lowest rates first. The default minimum is 80% of measured speed. Excludes static head, tank constraints, demand charges, minimum run times, starts and speed-dependent efficiency. |

Use the comparison for screening only. It never writes a speed command. Check system and pump curves, process conditions and starting constraints independently.

## Reproduce the learning study

Use a separate Python 3.12 environment for the optional CPU study. The demo uses the checked-in report, so operators do not need PyTorch.

```bash
python3 -m venv .venv-research
source .venv-research/bin/activate
python -m pip install -r requirements-research.txt
python -m lab fleet benchmark
python -m unittest discover -s tests -p 'test_lifetime_research.py'
```

Add `--csv runs/histories.csv` to evaluate the team's own data. Provide at least 45 independent histories with ten or more readings per asset. The header is `asset,hours,vibration_mg,temp_c,bus_a,failed`. Hours increase strictly. Only the terminal row may have failed=1. A final zero means the history is right-censored. Each partition needs at least three observed failures.

The [research code](../research/lifetime.py) splits whole machines before scaling, holds out the terminal observation, and trains on eight-reading windows. Censored examples penalize predictions below known survival time. A consistency penalty encourages adjacent forecasts to agree on the absolute failure hour. A validation set selects model checkpoints. The reduced temporal fusion encoder combines feature gates, a recurrent representation and attention. It omits static covariates and a future-input decoder. The separate survival forest uses one eighth-reading landmark per machine. Its observed-outcome Brier scores omit unknown outcomes and are descriptive only.

| Remaining life predictor | Mean absolute error per asset, hours |
|---|---:|
| Existing Extra Trees with historical trend features | 88.184 |
| Reduced temporal fusion encoder | 113.434 |
| Equal-weight neural ensemble | 121.867 |
| LSTM | 124.610 |
| GRU | 147.013 |

These results use **36 training, 12 validation and 12 held-out synthetic histories**. The comparison starts at reading eight for every model. The [original study](../reports/life.json) starts earlier, hence its different mean error. The existing forest remains the default. The ensemble's member spread describes disagreement. It is unsuitable as a calibrated interval. Exact Shapley contributions for one example use all 16 subsets of four channels with the training mean as reference. They explain the numerical forecast. Physical causes require inspection. No test machine failed in the forest's first 24 or 168 hours after the landmark. No 2,160-hour score was supportable.

## Pilot acceptance

The scorecard reports valid cadence slots, inspection outcomes, recovery checks, false reports per registered asset-month, recall using user-supplied missed incidents and return using verified costs and benefits. It assumes registered assets were present throughout the review window. Include downtime and manual reviews in a site reconciliation. Use a pre-agreed evaluation period and independently labeled outcomes. A short quiet trial without failures cannot establish detection performance.

Run `python tools/fleet_trial.py --size 1000` to reproduce the [short synthetic workload](../reports/fleet-scale.json). The test checks a thousand machines, 12,000 observations and the serialized summary. It excludes browser time, networking, disk performance, long histories and concurrent ingestion. Before a field trial benchmark those conditions, agree on monitoring coverage and false alert limits, validate sensor fault isolation and rehearse backup recovery. Keep site predictions advisory until the maintenance team signs off.
