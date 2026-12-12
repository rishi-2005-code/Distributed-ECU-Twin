# ECU communications contract

The isolated lab uses classic CAN at 500 kbit/s with 11-bit identifiers, eight data bytes, little-endian 16-bit fields and no remote frames. Signed fields use two's complement. Byte 0 is a modulo-256 sequence shared by one acquisition and the responding command. HIL and physical bench builds have separate ID ranges. Never bridge this teaching network to a vehicle.

| Meaning | HIL ID | Bench ID | Bytes 1–2 | Bytes 3–4 | Bytes 5–6 | Byte 7 |
|---|---|---|---|---|---|---|
| Motion | 0x101 | 0x121 | Shaft rpm | Signed 0.01 °C | Signed mg on X | 1 when valid |
| Power | 0x102 | 0x122 | Bus mV | Signed bus mA | Byte 5 is 0.1 Ω. Bytes 6–7 hold unsigned fan rpm | High fan byte |

Power marks an invalid reading with fan rpm 65535. A valid pair needs both validity checks, matching sequences and arrival times less than 10 ms apart. Duplicate and reverse sequences are rejected until the timeout. Sequence order recovers after 50 ms without an accepted pair. A reset never arms the drive.

| Message | HIL ID | Bench ID | Byte 1 | Bytes 2–3 | Byte 4 | Bytes 5–6 | Byte 7 |
|---|---|---|---|---|---|---|---|
| Controller reply | 0x110 | 0x130 | State | Duty in thousandths | Fan percent | Trip mask | Target in tens of rpm |
| Asynchronous stop | 0x111 | 0x131 | State | Zero | Fan percent | Trip mask | Zero |

State 0 is idle, 1 running and 2 tripped. The control loop targets 100 Hz. Setpoint telemetry truncates to the next lower 10 rpm. At the default 1,800 rpm the wire value is 180. The gateway listens for a complete pair followed by a command. It timestamps the row when the response arrives. A status-only update or missing pair has valid=0. Ignore sensor fields in invalid rows. CAN controller error detection and a sequence counter provide basic integrity checks. There is no cryptographic authentication.

## Latched faults

| Mask | Trigger in the example build |
|---|---|
| 0x001 | 50 ms without a pair after first reception, or controller TX queue failure |
| 0x002 | Invalid sensor status, nonfinite input or out-of-domain value |
| 0x004 | Temperature at least 70 °C |
| 0x008 | Bus current above 4 A |
| 0x010 | Speed above 2,850 rpm |
| 0x020 | 100 readings below 150 fan rpm with at least 40% fan command |
| 0x040 | Bus voltage below 9 V |
| 0x080 | 30 readings below 100 shaft rpm with drive duty above 40% |
| 0x100 | Local stop or withdrawn bench permit |
| 0x200 | Active controller loop service interval at least 20 ms |

The mask ORs simultaneous faults. Tripping requests zero drive and full cooling. To clear, obtain 30 fresh, fault-free samples with temperature below 50 °C, shaft speed below 90 rpm and measured supply current below 0.4 A. Send lower-case `c` on the local controller serial port. Wait another 30 stable samples and send `a` to arm. Send `x` for a software stop. The physical drive additionally requires its local active-low permit. On power-up only the second stable interval and arm are needed. Neither a serial command nor a software trip replaces an independent hardware stop.

## Data and scenario controls

Each gateway uses 115200 baud with newline-delimited CSV. A header is printed on boot. The CLI also supports attaching after boot. The column order is

```text
ms,seq,rpm,temp_c,accel_mg,bus_v,bus_a,load_ohm,fan_rpm,valid,duty,fan,target_rpm,state,faults
```

Time is unsigned local milliseconds. Duty and fan are fractions from 0 to 1. Split files on gateway reset or clock rollover. The host recorder rejects nonmonotonic files. For storage it appends a session ID, host time and source description to SQLite. Replay with `python -m lab serve --session 1` using the ID printed after a capture.

Only the virtual plant accepts scenario commands. A new scenario resets the simulation time and plant state while preserving CAN sequence order. Stop the HIL controller first. `?` requests the node identity on controller, plant and gateway builds. `!` on the plant prints tick count, missed full periods, missing command responses and transmit failures.

| Key | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | b |
|---|---|---|---|---|---|---|---|---|---|---|---|
| Case | healthy | drag | imbalance | winding | heat | fan | sensor | dropout | jam | brownout | bias |

The plant advances the last interval on each 10 ms boundary using the matched command. A missing expected reply selects zero drive for that interval. A deliberate dropout holds the last drive until an asynchronous stop arrives. The plant counts late ticks instead of silently catching up. Only physical timing measurements can establish whether a particular board set meets its deadlines.
