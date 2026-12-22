# Recorder troubleshooting (read-only)

A rejected capture must not be edited into an accepted capture. Keep its raw log and rejection manifest, identify the cause, and create a new session.

| Rejection | Check before repeating |
|---|---|
| CRC mismatch | Serial framing, cable and baud rate; never silently repair samples |
| Sequence discontinuity | Host buffering, dropped frames, recorder resets |
| Recorder timing failed | Timestamp gaps and host load |
| Gravity outside profile | Accelerometer range, orientation, mounting |
| Idle or rotation requirement | Correct declared mode and actual bench state |
| Session contents changed | Compare the original raw, CSV and metadata hashes; preserve both copies |

These checks concern recorded evidence, not physical equipment safety. Stop the experiment and follow the supervised bench procedure if electrical or mechanical conditions are uncertain.
