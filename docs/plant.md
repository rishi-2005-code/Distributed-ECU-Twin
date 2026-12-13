# Treatment plant, diagnostics and maintenance planning

[Project setup](../README.md#start-on-macos-or-linux) · [Empty site](fleet.md#start-with-an-empty-site) · [Bench and HIL checklist](../hardware/industrial/pilot-checklist.md) · [Evidence limits](assurance.md)

## Reproduce a conveyor jam

Run these commands from the checkout with the project environment active.

```sh
make all
python -m lab fleet demo
```

Open [Plant operations](http://127.0.0.1:8780/fleet/) and choose **Plant twin**. Under **Fault propagation**, click an event to jump to its minute. Select **Play** to advance. Change the duration from 300 to 180 minutes and run the scenario again. Try a pump outage, a cutter outage and both together. Select **Clear faults** then **Run scenario** for the reference case. The offline HTML includes the initial replay. Changing scenarios needs the local server.

![Simulated sewage treatment plant at the first overflow after a five-hour jam](treatment-line.png)

The 24-hour simulation samples each minute. Four level switches feed two alternating inlet pumps. A buffer feeds two alternating cutters. The conveyor drains the last screen. The lead pump and cutter change every six hours. A failed unit can trigger a standby change. The [decision function](../firmware/include/process.hpp) also checks input consistency and downstream capacity. This model has no actuator outputs.

| Scenario | First downstream stop | Screen backs up | Buffer blocks pumping | Upper switch | First overflow | Spill |
|---|---|---|---|---|---|---|
| Five-hour jam, base inflow 9.4 m³/h | 08:00 | 08:14 | 09:17 | 11:15 | 11:28 | 17.123 m³ |
| Three-hour jam, same inflow | 08:00 | 08:14 | 09:17 | — | — | 0 m³ |

Events show the first minute when each condition occurs in the disturbed run and is absent from the healthy run at that minute. Normal cycling can shift after a fault, so each event needs independent engineering interpretation. The day ends at minute 1,440. A disturbance crossing midnight is truncated.

```sh
python -m lab plant --mask 16 --start 480 --duration 300 --inflow 9.4 --trace build/jam.csv
python -m lab plant --mask 16 --duration 180
python -m lab plant --mask 5
python -m lab plant --campaign
```

Use a new trace filename for each run. Combine fault values by addition. The values in order are pump A 1, pump B 2, cutter A 4, cutter B 8, conveyor jam 16, surge 32, inconsistent level 64, missing level ECU 128, power loss 256, reduced pumping 512, cutter restriction 1,024 and quality loss 2,048.

The [model](../firmware/native/line.cpp) assumes nominal 5 hp machines, a 20 m³ wet well, an 8 m³ buffer and a 4 m³ screen. Power, flows, acceptance fraction and the ₹6 and ₹12 per kWh tariffs are illustrative. The dashboard compares three schedules, filters out alternatives with higher spill or lower accepted volume than fixed rotation, then prefers the lowest cost and fewer starts. A selected schedule can still overflow. The model omits hydraulics such as water hammer, electrical transients and treatment chemistry. Accepted volume is a production proxy, with no implication about effluent quality.

The [fault campaign](../reports/line-injection.json) varies one schedule, start, duration and inflow per mask. It checks water balance, capacity, disabled motors and blocked transfers. All 4,096 masks met the programmed invariants, and 3,850 runs overflowed. That count describes a deliberately stressed simulation and cannot estimate the frequency of real spills.

## Inspect a machine

Under **Twin & copilot**, compare P-001 and P-016. Both synthetic pumps have 1,004 operating hours. The urgent example has a 20.624% estimated 720-hour risk, versus 6.322% for the normal example. The demonstration deliberately assigns different survival patterns to each condition. Use the [forecast method](fleet-models.md#failure-risk-and-cost) to see when the estimator falls back to unstratified data.

**Baseline drift** compares the median of 12–24 valid, matched readings with the approved baseline. A shift of 1.5 normalized units prompts review. Indirect comparisons across load bands cannot train a replacement model. **Planning** compares two groups of 20 adjudicated telemetry alerts. A drop of 15 percentage points in confirmation rate flags review. Unreviewed events, independent inspections and communication outages do not count toward this metric. Logging missed faults independently remains essential.

### File-based inspections

Use your own instrument exports. The commands below analyze files without changing the fleet. Each input has a 64 MiB limit.

```sh
python -m lab fleet sense current runs/burst.csv --mains 50 --poles 4
python -m lab fleet sense thermal runs/temperature.csv
python -m lab fleet sense visual runs/now.png --reference runs/reference.png
python -m lab fleet sense sound runs/now.wav --reference runs/reference.wav
```

| Mode | Required input | Interpretation |
|---|---|---|
| Current | CSV headed `s,x_mg,y_mg,z_mg,ia,ib,ic,rpm`. Provide synchronized phases in amperes, steady speed, uniform sampling at ≥1 kHz and at least two seconds with resolved sidebands. | Host extracts eight features. A quantized neural network ranks nominal, rotor sidebands, imbalance and harmonic distortion. |
| Thermal | Radiometric °C matrix, comma separated, no header, at least 8 × 8. | Four connected cells at least 15 °C over the grid median flag a region. |
| Visual | Equal-sized, aligned images of the same area, at least 24 × 24. | Connected changed pixels flag a region. Changes in position and lighting can cause false positives. |
| Sound | Mono WAV files of at least one second each at the same 8–192 kHz rate. | A new prominent tone over the reference can trigger inspection. Match load, microphone position and surroundings. |

Append `--asset PU1 --end UNIX_SECONDS --record` with a registered ID and the acquisition time to save the digest and measurements in the site database. Preserve originals separately. An abnormal finding creates a review. Confirm it, schedule the job and record service. Use a fresh recording captured after repair, with the same reference when applicable, then verify recovery. A persistent finding returns to review.

The [current model](../reports/mcsa.json) scored 237/240 on independently seeded synthetic waveforms. It missed one rotor case and two imbalance cases. Use `python -m research.train_current` to reproduce the export and `make test` to compare integer logits in Python, C++ and the firmware parser. The host computes the spectrum. The optional `--device` current replay checks the on-board classifier. Sensor mounting, coupled faults and false-alarm rates require separate field evaluation.

## Plan and verify a repair

1. In **Work orders**, select job 1, record an inspection and mark it confirmed. Leave the order in review.
2. Choose **Planning**, select **North**, then **Propose slots**. The optimizer considers up to 24 reviews, one technician, parts on hand, occupied hours, criticality and condition risk over the next 48 hours. It penalizes delay and interruption of production. The rupee loss estimate uses the asset's hourly loss assumption. Unconfirmed jobs are previews only.
3. Select **Review slot** to check the proposed time and technician. **Approve & book** runs the checks again before making the reservation. In a site database, first supply a **Production profile** of 24 UTC hourly percentages. Use -1 for unavailable hours. The profile repeats each day.
4. Use **Log shift** for observed production. Availability is running time divided by planned time. Performance compares actual output with the ideal running rate. Quality is accepted output divided by total output. Overall equipment effectiveness (OEE) is accepted output divided by ideal planned output. Missing denominators are shown as unavailable. Overlapping shifts for one line are rejected.
5. **Download draft CSV** shows suggested replenishment, including stock, lead time, backlog and condition risk. The risk estimate assumes continuous duty and constant hazard during lead time. Review the forecast with stores personnel. It creates no purchase order.
6. **Download report** exports printable HTML with machine condition, maintenance, energy, shifts, suggested parts and the journal digest. The host can produce the same report for a particular site or save one snapshot per UTC date when the service is running.

```sh
python -m lab fleet report runs/review.html --site West
python -m lab fleet serve --reports runs/daily
```

## Work offline and monitor multiple sites

Use the [site login procedure](fleet.md#start-with-an-empty-site). Visit [Technician log](http://127.0.0.1:8780/fleet/mobile/) on the local host. On a managed phone, use the approved HTTPS site origin. A trusted reverse proxy must preserve the Host header and restrict access. Set `FLEET_ORIGIN` to the exact allowed HTTPS origin without a trailing slash. Keep the local backend on loopback. The training demo has no site accounts.

1. Set a separate offline passphrase and connect with the site password and authenticator code. Wait for the first sync before disconnecting.
2. Record inspection notes or completion of work assigned to you. The app caches its shell and encrypts the job pack and pending changes in IndexedDB. It locks after five minutes of inactivity. A forgotten passphrase or erased browser storage can lose unsent work.
3. Reconnect under the original account and installation, then sync. Retries are deduplicated. A conflicting server edit keeps the note on the device for manual comparison. Approval and recovery verification stay in the main console.

**Pilot & devices** displays signed site summaries and recent access, device and communication events. See the [private reporting hub](../deployment/fleet/README.md) for enrollment and optional deployment units. Each site publishes only aggregate counts, energy and pending work. Each database represents one trust boundary.

Further reading includes [service worker lifecycle](https://developer.mozilla.org/en-US/docs/Web/API/Service_Worker_API/Using_Service_Workers), [browser key derivation](https://developer.mozilla.org/en-US/docs/Web/API/SubtleCrypto/deriveKey) and [NIST guidance on operational technology security](https://csrc.nist.gov/pubs/sp/800/82/r3/final).
