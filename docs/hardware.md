# Building the laboratory rig

Start with the desktop test, then the isolated three-board HIL configuration. The physical motor configuration is a separate experiment. Hardware operation has not been validated. Do not use this prototype on a vehicle, a mains-powered machine or an unattended motor.

## Minimum hardware for HIL

| Quantity | Part |
|---|---|
| 3 | Classic ESP32-WROOM-32 development boards with USB data cables |
| 3 | 3.3 V compatible high-speed CAN transceiver modules, for example SN65HVD230 |
| 2 | 120 Ω end terminations including any resistors already fitted to modules |
| 1 | Short CANH/CANL twisted pair with a common reference and short stubs |
| Optional | Two LEDs and separate 330 Ω series resistors on the controller |

Use the classic WROOM pinout. Boards with PSRAM or other ESP32 variants can reserve these pins. With power off, connect each GPIO17 to its transceiver TXD, GPIO16 to RXD, and share the 3.3 V supply and GND for that node. Verify the module is in normal high-speed mode and that RXD is 3.3 V compatible. Connect CANH to CANH and CANL to CANL along the trunk. Fit one termination across CANH and CANL at each end. Check module schematics for built-in terminations. The unpowered parallel resistance should be close to 60 Ω. Power the isolated nodes over USB. No motor, external power driver or vehicle harness belongs on this HIL setup.

### Flash the three boards

Use the Python environment from the root README. Replace the example serial port names with those shown by PlatformIO. Close all serial monitors before opening ports in Python.

```bash
python -m pip install platformio
pio device list
pio run -e plant -t upload --upload-port /dev/cu.PLANT
pio run -e controller -t upload --upload-port /dev/cu.CONTROL
pio run -e gateway -t upload --upload-port /dev/cu.GATEWAY
python -m lab hil --plant /dev/cu.PLANT --controller /dev/cu.CONTROL --gateway /dev/cu.GATEWAY --cases healthy dropout --out runs/hil-01
python -m lab serve --csv runs/hil-01/dropout.csv
```

Use an unused output directory. Omit `--cases healthy dropout` for all eleven scenarios. The runner sends an identity query to each node and aborts if a role is wrong. It deliberately stops the simulated loop before resetting each scenario, then clears, arms, records and stops it. Every run takes approximately 24 seconds. It saves individual traces and `hil.json`. A failed check returns a nonzero exit code. Keep raw logs even on failure. For an interactive test, open the controller at 115200 baud and use the [serial commands](protocol.md). Opening some USB serial ports resets the board.

### How to evaluate a hardware run

- Inspect the median interval and the tails of the interval distribution. Check CANH/CANL and the PWM command with suitable laboratory instruments if precise latency matters. USB timestamps include scheduling delay.
- Require steady speed within 35 rpm of 1,800 before injection. Check zero requested duty on every tripped frame, a latched response to the six abrupt faults and continued tracking during progressive degradation.
- Inspect the plant's overrun, transmit error and command-miss counters. A pass requires all three to be zero. The cadence gate requires 98% of received intervals in 6–14 ms and median 9–11 ms. The deliberate loss test allows sequence gaps.
- If no data arrives, verify node roles, bus IDs, grounding, transceiver mode and end termination. A CAN node needs another active node to acknowledge frames. Correct wiring while powered off and restart the nodes after a bus-off event.

## Optional physical motor bench

Use four boards with the same CAN wiring. Reflash the simulator/controller boards with the appropriate **bench** roles. Add the fourth board for the second measurement channel. Never connect the HIL controller outputs to a power stage.

| Firmware environment | Pins and function |
|---|---|
| `monitor` | GPIO21 SDA, 22 SCL to MPU6050 at 0x68, GPIO34 for TMP36 output, GPIO27 for six falling edges per shaft revolution |
| `electrical` | GPIO21 SDA, 22 SCL to INA226 at 0x40, GPIO27 for two fan tach pulses per revolution |
| `drive` | GPIO25 motor PWM, GPIO26 cooling PWM, GPIO32 active-low local permit with pull-up |
| `bench_gateway` | USB CSV output for the physical ID range |

Use a low-voltage, current-limited test supply, a small brushed DC motor, compatible generator, properly aligned guarded coupling, suitably rated load bank, power-off disconnect, fused wiring and a drive stage with independent current limiting and an enable that defaults off. Select them from measured motor and driver specifications. Size the load bank for the worst-case generated voltage and provide thermal protection. The nominal simulation constants and software limits cannot establish hardware ratings.

- Both PWM signals are 3.3 V active-high logic, 18 kHz, 10-bit. Use compatible driver inputs with hardware pull-downs and a separate independent disconnect. GPIO pins cannot supply a motor or fan. Verify PWM behaviour during boot, reset and power loss with the power stage disconnected.
- Keep tach and encoder signals at 3.3 V logic. Use appropriate pull-ups or level translation for open-collector and higher-voltage outputs. The six-pulse shaft assumption is essential. Change the PPR constant before using another encoder. Use the tach interface specified by the fan manufacturer.
- The TMP36 channel expects 500 mV at 0 °C plus 10 mV/°C. Verify the reading against a reference. Place a suitable pull-down on the ADC line to make an open sensor read below the validity window. The example monitors one accelerometer axis. Mount that axis perpendicular to the shaft and check for clipping.
- Use correctly rated isolated measurement circuitry where required. The INA226 example measures the motor driver input supply separately from the cooling and logic supply. It assumes a 10 mΩ shunt with a 2.5 µV shunt-voltage step. Confirm the actual module value and polarity. Set `SHUNT_OHMS` and the measured fixed generator `LOAD_OHMS` in [sensors.hpp](../firmware/src/sensors.hpp). An adjustable load requires synchronized load measurement for the observer.
- Review each part's supply limits and board pinout. Use correctly rated wiring outside the breadboard for any motor current. Guard the shaft and load bank. Never create a physical jam, imbalance, cooling failure or overheat to reproduce a simulated fault.

### Commissioning order

1. Have a laboratory supervisor review the mechanical guard, hardware stop, current limit, thermal cutout and the driver interface. Confirm the unpowered command is off. Test the independent stop with the shaft disconnected.
2. Leave GPIO32 open and the driver disabled. Check speed pulses, shunt gain, current sign, temperatures, load resistance and fan feedback against instruments. Verify that removing any measurement board produces zero commanded duty.
3. With outputs connected only to indicator loads, verify start, stop and fault reset. A trip requires a local clear and a subsequent arm. Check timings with instruments. The firmware has no certified watchdog or redundant safety path.
4. Only after verifying the hardware protection, commission at a limited operating point suited to the actual motor. Retune gains, target and trip thresholds first. The example target is 1,800 rpm. The permit contact connects GPIO32 to GND only while held. Withdrawal trips the running controller. An independent disconnect must also remove power if firmware freezes.
5. Record a healthy baseline and validate the twin on new conditions. Do not use synthetic fault classifications to make maintenance or safety decisions.

```bash
python -m lab capture --device /dev/cu.GATEWAY --seconds 30 --out runs/healthy.csv
python -m lab calibrate runs/healthy.csv --out runs/motor.json
python -m lab serve --device /dev/cu.GATEWAY --motor runs/motor.json
```

Live view keeps the most recent 6,000 samples in memory. Capture and live view must not open the same port simultaneously. Real deployment would require validated sensor conditioning, a qualified protection design, repeated timing tests and field data.

## Hardware references

- [Espressif TWAI driver and external transceiver](https://docs.espressif.com/projects/esp-idf/en/release-v5.1/esp32/api-reference/peripherals/twai.html)
- [ESP32 DevKitC pin assignments](https://docs.espressif.com/projects/esp-dev-kits/en/latest/esp32/esp32-devkitc/user_guide.html)
- [TI INA226 data sheet](https://www.ti.com/lit/ds/symlink/ina226.pdf)
- [Analog Devices TMP36](https://www.analog.com/en/products/tmp36.html)
- [TDK MPU6050 register map](https://invensense.tdk.com/wp-content/uploads/2015/02/MPU-6000-Register-Map.pdf)
- [OSHA rotating machinery hazards](https://www.osha.gov/etools/machine-guarding/introduction/hazardous-motions-actions)

## Metered load variant and bench evidence

Select exactly one of `electrical` and `electrical_metered`. The latter reads a second INA226 at 0x41 for voltage across the resistive load and load branch current. It assumes the same shunt resistance as the supply meter at 0x40. A missing meter invalidates the sample. Below 0.25 V the ratio is unobservable and the code uses the configured startup load. Above this threshold it requires positive current above 5 mA and a 2–25 Ω result. These are software plausibility limits. Verify the actual shunts and conversion alignment against independent instruments. Separate I²C reads do not provide simultaneous acquisition. Load transitions are excluded from parameter updates.

Each classic dual-core ESP32 runs a FreeRTOS cycle task on core 1 and a publisher on core 0. The cycle task wakes every RTOS tick. Paired readings and control still target 10 ms intervals. The gateway queues at most 32 records for USB and edge inference. A full queue increments the loss counter. The cycle task subscribes to the 3 s task watchdog. The controller separately monitors stale data and active service intervals. Measure the actual tick rate, bus latency, queue drops and independent output disable time under load. Neither cross-compilation nor the watchdog guarantees deadlines.

For an expanded test, follow the isolated HIL setup above and run the following with a new output directory. This takes about 55 minutes plus port and setup overhead. No physical drive or motor is permitted on this simulated plant network.

```bash
python -m lab hil --plant /dev/cu.PLANT --controller /dev/cu.CONTROL --gateway /dev/cu.GATEWAY --trials 12 --out runs/hil-01
python -m lab audit --csv runs/hil-01/dropout-00.csv
```

Store a wiring revision, firmware inventory and hashes, calibration certificates or reference readings, room conditions, independent trace and signed test notes with each run. Include all failed runs. If commissioning a separate guarded motor bench, use the bench gateway in capture mode and keep its data separate. For a passive interface see the [CAN hub](../hardware/hub/README.md).
