# P1 • Motor and pump acquisition bench

**Design for laboratory review. No assembly, electrical qualification, environmental rating or powered trial is implied.** Keep the existing unloaded motor stand dry and separate. P1 observes a self-contained, guarded, low-voltage recirculation trainer through its isolated instrument outputs. It has no drive, trip or interlock outputs.

![Routed bare carrier](carrier.png)

## Prototype parts and interfaces

|Quantity|References|Specification|
|---|---|---|
|1|carrier|104 × 55 mm, 2 copper layers. Four Ø3.2 mm mounting holes. See `plate.scad` for a dry mounting adapter.|
|1|module|ESP32-DevKitC V4 with male headers, USB down toward USB legend. Power only from USB.|
|2|J2, J3|1×19 female, 2.54 mm pitch, 25.40 mm row spacing. Check actual module against drawing before fabrication. J2 pin 14 is signal return.|
|6|J4–9|1×2 male, 2.54 mm pitch. Square pad 1 signal, pad 2 shared return.|
|6 each|R1–6, R7–12, C1–6|0805, 1 kΩ series and 100 kΩ shunt (1%), 100 nF X7R shunt. TP1–6 at each ADC.|
|1 set|external|Isolated DC signal conditioners, guarded trainer and traceable independent reference instruments. Record model, serial, range and uncertainty for each.|

Signal path on every input is header → series resistor → test pad and ADC. The shunts return to common ground. No isolation, surge protection, power conversion or industrial connector on this board. **Only conditioned slow 0.5–2.5 V DC signals**, including RMS vibration from an external instrument. No direct loop current, raw accelerometer, drive terminal, line voltage or 24 V connection. Do not infer waveform spectra from this 10 Hz stream. Use a qualified lab and manufacturer procedures for the trainer, its containment, isolation, guarding and shutdown. Keep electronics dry and separate. Do not create faults on a running machine.

|Header|GPIO|Reference instrument|Fixture scale only|
|---|---|---|---|
|J4|36|shaft tachometer|0–3600 rpm|
|J5|39|true input power meter|0–0.1 kW|
|J6|34|differential head across pump|0–10 m water|
|J7|35|inline flow reference|0–2 m³/h|
|J8|32|bearing housing RMS monitor|0–500 mg|
|J9|33|motor case contact probe|0–100 °C|

## Review and qualification

1. Open `carrier.kicad_pcb` with KiCad 10. `make water-cad` runs DRC and generates copper, paste, mask, silkscreen, outline and drill review files in `build/water/carrier-review.zip`. `tools/water_board.py` regenerates the layout using Debian KiCad libraries. Check fit, polarity, USB access, antenna clearance, return paths, continuity and instrumentation isolation before powering. DRC alone cannot establish them.
2. Build `pio run -e pump_rig` and provision the dedicated board using the lab's approved procedure. With the trainer isolated, calibrate each channel against a traceable low-voltage reference at both ends and verify intermediate points. Use actual reported ADC mV for `mv_low` and `mv_high`, physical low and full-scale difference for `zero` and `span`. Include divider loss and ADC nonlinearity in the error budget. Each input needs at least 500 mV span. Preserve the original calibration sheet.
3. Record a stopped interval, then two or more distinct normal steady duties on the trainer. `python -m lab water capture --device /dev/ttyUSB0 --frames 1200 --out build/run.p1` records without issuing control commands. Frames are ASCII P1, uptime ms, sequence, six mV values, flags, CRC16 CCITT initialized at FFFF over bytes before the last comma. Flags 0–5 indicate open/out-of-range and bit 6 indicates a late cycle. Retain flagged runs for investigation.
4. Copy `profile.json`, replace fixture values with approved tolerances, instrument identifiers, positive uncertainty bounds and independent synchronized readings. Mark non-overlapping windows by zero-based frame index and count (≥20). `python -m lab water qualify build/run.p1 my-profile.json` checks every frame, worst absolute error plus uncertainty in each window and hydraulic power plausibility. A pass is a numerical comparison only. Store raw bytes, profile, independent log, timestamps and report together for review.
5. Rehearse without equipment using `make build/water_capture` then `./build/water_capture > build/fixture.p1` and `python -m lab water qualify build/fixture.p1 hardware/pump/profile.json`. This fixture never earns pilot credit.

Reference [header assignments](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32/esp32-devkitc/user_guide.html), [drawing](https://dl.espressif.com/dl/schematics/esp32_devkitc_v4_dimensions.pdf) and [ADC API](https://docs.espressif.com/projects/arduino-esp32/en/latest/api/adc.html).
