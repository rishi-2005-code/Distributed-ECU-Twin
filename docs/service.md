# Local maintenance references

## M01 | Shaft friction and drag
Compare matched load and speed intervals. Increased duty, armature current and friction with nearly constant speed support a drag hypothesis. An incorrect generator resistance can produce the same pattern. Review mechanical inspection records after isolation.

## M02 | Winding resistance and heat
Separate temperature-dependent copper resistance from changes in the connections. Compare resistance only at similar temperatures and stable load. A thermal trip takes priority over the estimate. Escalate to the lab supervisor.

## M03 | Imbalance, vibration and bearings
A strong once-per-revolution peak can also indicate mounting problems. Compare the same operating point and sensor orientation. Check acquisition bandwidth before interpreting an envelope peak. A 100 Hz gateway trace cannot resolve the bearing carrier.

## M04 | Sensor fault and temperature bias
Compare a reference instrument with the last valid samples and calibration record. Invalid data or a broken sequence invalidates the current estimate. Review timestamps before interpreting any drift.

## M05 | CAN telemetry timeout and timing overrun
Inspect the freeze frame, gaps, sequence jumps and the node health counters. A missing USB row alone cannot establish CAN loss. Compare an independent bus capture with the gateway timestamps.

## M06 | Overcurrent, stall, overspeed and local stop
Preserve the trip log and refer the stopped rig for supervised inspection under the laboratory isolation procedure. Check the pre-trip trace against the independent protection record. Do not infer the mechanical cause from the fault bit.

## M07 | Fan stalled or high temperature
Compare measured fan speed against requested cooling and the pre-trip temperature trend. Missing tachometer pulses can resemble a fan fault. Request a supervised inspection of the isolated system.

## M08 | Undervoltage and brownout
Compare the final bus voltage readings with an independent supply log. A reset may interrupt the recording. Split logs at restarts and preserve the original timestamps.

## M09 | Pump leakage, flow and rotor sidebands
Compare flow, head and line current under matched valve and supply conditions. Slip sidebands are screening indicators. Verify speed stability, supply frequency and frequency resolution before assigning a cause.

## M10 | Remaining useful life and forecasts
The short vibration forecast estimates time to a demonstration threshold. Hours of remaining life require independent assets with known terminal failures. Check held-out error and uncertainty before interpreting any estimate.
