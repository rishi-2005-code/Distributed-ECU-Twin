# 6 V motor recorder

**Status — designed and cross-compiled. Physical validation is open.** This separate, measurement-only ESP32 profile lets a lab collect speed, case temperature, acceleration, voltage and current before connecting any control loop. It supports one unloaded motor, one direction and no attached shaft hardware. It has no motor output, CAN commands, automatic start or fault reset. Keep the [higher-power CAN bench](../../docs/hardware.md) separate. Its drive firmware, motor model and wiring are incompatible with this rig.

![Top view of the bench with mounting positions](layout.svg)

[CAD review pack](review-files.zip) · [OpenSCAD](bench.scad) · [KiCad board](sensor-link.kicad_pcb) · [Recording software](../../lab/bench.py) · [Firmware](../../firmware/src/recorder.hpp)

## Try the entire recording path without a motor

After the repository's Python setup, run the following from the root. Use a new directory for every session.

```bash
make build/recorder_test
python -m lab bench demo --out runs/example
python -m lab bench audit runs/example
```

The included C++ test source emits a three-second **synthetic** recording using the firmware encoder. Expect 300 samples, approximately 450 rpm, 25 °C, 6 V, 40 mA and 10 mg AC vibration. The demo cannot be exported as an active machine. The serial integration test also uses a software peer.

## Parts for design review

| Count | Item | Selection or constraint |
|---:|---|---|
| 1 | Classic ESP32-WROOM-32 development board | PlatformIO `esp32dev`, USB data cable and insulated carrier |
| 1 | [Pololu 5106](https://www.pololu.com/product/5106) | Low-power 6 V 29.86∶1 motor with integral 12 CPR encoder, rear connector and matching six-wire cable |
| 1 | [Pololu 1089 extended bracket](https://www.pololu.com/product/1089/resources) | One bracket from a pair, captured nuts and two #2-56 screws long enough for the stack. Verify length against the actual parts |
| 1 | [MPU-6050](https://invensense.tdk.com/wp-content/uploads/2015/02/MPU-6000-Register-Map.pdf) breakout | 3.3 V compatible, AD0 low, rigid insulated carrier matching 20 mm mounting centres |
| 1 | [INA226](https://www.ti.com/lit/ds/symlink/ina226.pdf) breakout | 3.3 V logic, address 0x40, verified 0.100 Ω precision shunt, at least 0.25 W. A 0.010 Ω board gives a tenfold current scale error with this firmware |
| 1 | [TMP36](https://www.analog.com/media/en/technical-documentation/data-sheets/tmp35_36_37.pdf) | Insulated case contact, 100 nF supply bypass at the sensor. Check the package pin diagram |
| 1 set | Sensor Link PCB and 2.54 mm headers | One 1×6, two 1×3 and two 1×4 headers, keyed or strain-relieved cable assemblies, M3 standoffs |
| 1 set | Mechanical parts | 240 × 140 × 4 mm rigid insulating plate, 6 mm riser, fastened guard, M3 fixings and feet, cable grommet and clamps |
| 1 set | Independent motor supply and isolation | Isolated current-limited laboratory DC supply capped at 6 V, source fuse, DC-rated latching disconnect and manual restart protection selected by the supervising lab |
| 1 set | Motor suppression and wiring | Keyed fixed-polarity motor lead, flyback diode rated for motor current and reverse voltage, 100 nF ceramic across motor leads, 10 kΩ bleed resistor, insulated terminals, separate power harness |
| 1 set | Reference instruments | Calibrated DMM and current reference, surface thermometer, non-contact tachometer and scope or logic analyser |

## Connections

![Sensor Link PCB render](sensor-link.png)

The square pad is pin 1. Read down each header with the title at the top. The board distributes 3.3 V and low-current signals only. It contains no regulators, isolation, level shifting, pull-ups or motor protection. Use short point-to-point cables, check breakout pin ordering and verify the netlist with a meter.

| Header | Pins in order | Destination |
|---|---|---|
| J1 ESP | 3V3, GND, SDA, SCL, TEMP, TACH | ESP32 3V3, GND, GPIO21, GPIO22, GPIO34, GPIO27 |
| J2 IMU | 3V3, GND, SDA, SCL | MPU-6050 at 0x68 |
| J3 INA | 3V3, GND, SDA, SCL | INA226 at 0x40. Its power terminals stay off this PCB |
| J4 TMP | 3V3, GND, TEMP | TMP36 supply, ground, voltage output |
| J5 ENC | 3V3, GND, TACH | Encoder pin 4 blue, pin 1 green, pin 3 yellow. Insulate unused B pin 2 white |

![Independent power circuit with monitor upstream of both motor contacts](power.svg)

- **Power path.** Connect the isolated positive supply through the source fuse to INA226 IN+. Place a 10 kΩ bleed resistor from IN+ to supply negative. Sense VBUS at IN−. Route IN− through the independent DC disconnect and manual restart circuit to motor M1, red pin 6. Motor M2, black pin 5, returns directly to supply negative. Reference the INA226 signal ground to supply negative at one point after reviewing USB grounding. Motor current must bypass all signal headers.
- **Switching.** Keep the current monitor upstream of the motor contacts. Fit the flyback diode cathode at M1 and anode at M2, and suppression capacitor across M1 and M2. Never reverse these power leads. The lab must verify supply-loss and switching transients against the [INA226 input limits](https://www.ti.com/lit/ds/symlink/ina226.pdf) and select any additional clamping before commissioning. See [motor noise guidance](https://www.pololu.com/docs/0j15/9).
- **Isolation.** VBUS measures the supply after the shunt. It may remain live with the disconnect open. The power metric uses this voltage and circuit current, so it includes downstream contact and lead losses. For the idle test, physically disconnect the motor supply at the source and verify absence of voltage before enabling USB logging. For wiring work, isolate both power sources.
- **Voltage limits.** Power the ESP32 by USB and the sensors from its checked 3.3 V rail. The encoder outputs pull up to their own supply. Verify every logic signal remains at 3.3 V or below. Check combined breakout pull-ups, rise times and supply headroom before using 400 kHz I²C.
- **Encoder.** One channel and one edge give three counts per armature revolution, about 89.58 per output turn. Speed magnitude is 60 million divided by edge period in microseconds and by 89.58. The firmware rejects pulses under 200 µs apart and reads zero after 250 ms. It cannot establish direction or distinguish a stopped motor from lost pulses in isolation.
- **Acquisition.** The MPU-6050 uses ±2 g, a nominal 21 Hz low-pass filter and a 100 Hz output. The TMP36 conversion is (mV − 500) / 10 °C. INA226 bus counts scale by 1.25 mV and signed shunt counts by 2.5 µV divided by 0.100 Ω. Readings are sequential. Case temperature is a proxy. Vibration is the root sum of three channel variances after removing each mean. The recorder targets low-frequency trends. It does not resolve high-frequency bearing carriers.

## Mechanical and safety review

The ZIP contains the PCB plots, drill file and DRC report, the 2D base outline and holes in DXF and separate binary STL files for the base, riser and cover. Units are millimetres. Coordinates start at the lower left of the plate. Centre the bracket at (173, 70) on the riser with the shaft facing right. Its two screw centres are 18 mm apart. Route the rear harness through the protected 12 mm opening at (150, 94). Fix the IMU carrier at (166, 94) and (186, 94). Keep the orientation and attachment repeatable. Verify cable bend radius, board clearances and the four guard fasteners against real parts. The preview shows approximate envelopes. Select guard material, thickness, fasteners and mounting for the actual risk assessment. A printed cover alone has no certified containment rating.

Regenerate with KiCad CLI 10, OpenSCAD 2021.01, NumPy and trimesh 4 or 5. The optional board generator requires the KiCad 10 Python bindings and stock footprints in the Linux system path. `make bench-cad` uses the committed board, checks connectivity and geometry, then writes `build/review-files.zip`. The geometry check tests for a closed volume, expected extents and through-hole count. It cannot verify component fit, electrical protection or strength.

Have a qualified lab supervisor review the setup against local procedures and [machine guarding principles](https://www.osha.gov/laws-regs/regulations/standardnumber/1910/1910.212). Secure the base, restrain cables and exclude access to rotating parts. Isolate power, prevent restart and verify zero energy before changing anything. Check the disconnect and restart inhibit with the motor disconnected. Do not intentionally stall, overload, heat, unbalance or run this motor to failure. Use simulated faults for the demonstration. No mains, vehicle or industrial machine connection is intended.

## Commissioning and acceptance

1. With the motor supply isolated, inspect polarity, shunt value, actual board pinout and clearances. Verify ground paths, sensor IDs, scale and axis orientation. Confirm the guard is fastened. Record the hardware revision, instrument IDs and reference readings in the [commissioning log](commissioning.csv).
2. Use a dedicated board. Select its USB port from `python -m serial.tools.list_ports`. Flash only the recorder target. The example port is a placeholder. A serial open can reset the board.
3. Capture the idle case with motor power disconnected. Check against reference temperature and the stationary gravity vector. Investigate any failure before proceeding.
4. Only after lab approval, use independent manual power with the guard secured. Check speed, voltage, current and temperature against independent instruments at stable no-load operation. The vendor lists 450 rpm and 40 mA at 6 V as nominal values. They are neither acceptance limits nor calibration references. Stop and isolate if readings are abnormal. Repeat at matched conditions on separate days. Verify loss of USB cannot defeat the independent power disconnect.

```bash
python -m pip install platformio
PORT=/dev/cu.usbserial-EXAMPLE
pio run -e recorder -t upload --upload-port "$PORT"
python -m lab bench capture --device "$PORT" --asset M01 --mode idle --seconds 30 --out runs/idle-01
# Only after supervised approval and stable guarded rotation
python -m lab bench capture --device "$PORT" --asset M01 --mode rotation --seconds 30 --out runs/rotation-01
python -m lab bench audit runs/rotation-01
```

Add `--hours` with the actual cumulative running hours from the asset log when known. Without a reading, a session can still be reviewed. Each session uses a fresh directory. The raw log, decoded CSV and JSON manifest with SHA-256 digests stay under `runs/`. The audit recomputes all metrics and checks for accidental changes. Digests and a serial ID cannot authenticate physical provenance.

The 230400 baud recorder responds only to `?` with `ID recorder-v1`. Each line contains `ms,seq,rpm,temp_c,ax_mg,ay_mg,az_mg,bus_v,bus_a,flags,CRC`. The hexadecimal CRC-16/CCITT-FALSE covers all bytes before the final comma. Flags are additive — IMU failure 1, meter failure 2, temperature range 4, acceleration clipping 8, late cycle 16 and electrical range 32. The software rejects any flag, CRC error, sequence loss, implausible scale, incompatible motion or timing failure. It checks that at least 98% of sample gaps lie within 6–14 ms. Rejected runs retain the original bytes and an error record. Acceptance only establishes basic data quality.

With at least six accepted serial rotation recordings of a single motor at distinct, known operating hours, export an active history. Keep operating point, sampling schedule, mounting and session length consistent.

```bash
python -m lab bench series runs/rotation-* --out runs/active.csv
# Only with independently labelled, comparable completed histories
python -m lab life --train runs/history.csv --live runs/active.csv
```

The exporter sets every failure flag to zero. It cannot manufacture known end-of-life labels. The training command requires at least 45 distinct completed machines and disjoint active IDs. Neither the external bearing benchmark nor synthetic data supplies those labels for this rig.
