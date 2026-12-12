# Physics, inference and evaluation

## Test article

A one-quadrant averaged chopper drives a brushed permanent-magnet DC motor coupled to a resistively loaded permanent-magnet generator. The generator armature time constant is neglected. Reducing the load resistance increases generator current and opposing torque. The simulated shaft is rigid and has no backlash. The model uses SI units except for the exported rpm, degrees Celsius and acceleration in milligravity.

For motor current i, speed w, temperature T, fan fraction f and duty d, the C++ plant uses

```text
L di/dt = d Vbus - R i - K w
J dw/dt = K i - [B + Kg² / (Rg + RL)] w
C dT/dt = R i² + 0.35 B w² + Q - (0.17 + 0.65 f)(T - Tamb)
Vgen = Kg w RL / (Rg + RL)
Ibus ≈ d i
```

The generator voltage is derived and can be used to estimate the power dissipated in RL. The thermal equation assigns 35% of the mechanical loss to the motor case. This is an illustrative modelling choice. The fan approaches commanded airflow by 6% per tick. A blocked shaft sets speed to zero in simulation. Current and speed cannot reverse. No switching ripple, magnetic saturation, bearing resonance or battery dynamics are simulated.

| Parameter | Nominal |
|---|---:|
| Motor resistance R and inductance L | 1.4 Ω and 10 mH |
| K in SI units | 0.032 |
| Combined inertia J | 0.00024 kg m² |
| Viscous coefficient B | 0.00012 N m s/rad |
| Generator Kg and Rg | 0.026 V s/rad and 1 Ω |
| Case thermal capacitance C | 8 J/K |
| Nominal supply and ambient | 12 V and 25 °C |

Each seed varies friction by up to 6.5%, resistance by 4%, ambient by 2 °C and supply by 0.4 V. The plant integrates ten RK4 substeps per 10 ms control tick. The controller consumes quantized frames, ramps the speed reference by 18 rpm per tick and combines a back-EMF feedforward term with PI feedback. Conditional integration limits windup. The ceiling starts dropping above 55 °C. The fan starts at 40 °C and releases at 36 °C.

## The observer

Python predicts the next measurement using two implicit Euler steps, the previous command and voltage, and a nominal motor. It stores the prediction **before** applying weak speed and thermal feedback (gains 0.01 and 0.001). The armature current is a hidden state. An invalid pair, nonconsecutive sequence or interval outside 4–16 ms breaks continuity. The next usable sample reinitializes the observer. Residuals equal measurement minus prediction. The first temperature sets an ambient estimate constrained to 15–35 °C. A warm restart can bias that estimate.

For calibration record a **healthy**, cold run with a known generator load. The steady-state estimator divides supply current by duty and estimates R and B from the two equilibrium equations. It discards low duty, low current, low speed and unsettled intervals. It takes medians after at least 200 accepted samples. Repeat with another speed and load before using the fit. It assumes an ideal converter. Driver losses, current offsets and incorrect generator constants bias the results. Applying new coefficients changes the distribution seen by the synthetic classifier.

## Fault experiment

| Name | Stimulus from 5 s | Expected response |
|---|---|---|
| healthy | No fault | Track 1,800 rpm as RL changes |
| drag | B rises by 170% over 10 s | Current rises with speed regulation |
| imbalance | Acceleration at shaft frequency increases | Increasing 1× peak |
| winding | R rises by 65% over 10 s | Larger drive demand |
| bias | Temperature reading drifts up to +12 °C | Thermal residual |
| heat | 95 W simulated external heating | Thermal trip |
| fan | 24 W extra heat with zero fan feedback | Fan trip, possibly later thermal trip |
| sensor | Reject sensor validity | Immediate sensor trip |
| dropout | Suppress measurement pairs for 250 ms | Timeout at 50 ms since last valid pair |
| jam | Lock the simulated shaft | Overcurrent trip at the default point |
| brownout | Reduce supply by 4 V | Undervoltage trip |

Inject faults only into the mathematical model. The abrupt faults use rule-based protection. They are outside the five classifier labels. Other speeds can reach duty or protection limits earlier than the default.

## Maintenance analytics

The classifier consumes one-second windows with a half-second hop. It rejects incomplete windows, non-running states, setpoint ramps and average speed below 800 rpm. Features include mean speed, current, temperature, duty, voltage and load, centered vibration RMS, crest factor, kurtosis, Hann-windowed FFT peak, shaft-order amplitude, temperature trend, and six residual statistics. At 100 Hz only low-frequency vibration below 50 Hz can be studied. This sampling rate cannot resolve typical high-frequency bearing impacts.

A balanced 96-tree random forest supplies a class and averaged tree probabilities. The displayed agreement is uncalibrated. An 80-tree isolation forest trained on healthy windows gives a second indication of novelty. They can disagree. A five-window linear fit extrapolates the time to an illustrative 80 mg inspection limit only if the trend is rising, the fit error is small and the crossing is within 10 seconds. A blank field means no supported estimate. Predicting remaining component life would require independent, labelled run-to-failure records.

The training set uses 16 seeded machines and the evaluation set uses 8 different machines. Each machine experiences five scenarios. Splitting by seed keeps correlated windows from the same machine on one side. Case names, fault masks and elapsed time are excluded from model features. The primary benchmark starts scoring degradation at 7 s. The shifted test starts at 6 s, changes speeds and perturbs recorded temperature, current, speed and acceleration. The perturbations affect inference only. A detection delay requires two consecutive correct labels after onset and is measured from 5 s.

The binary comparison counts any degradation as positive. The two hand-written baselines deliberately have limited coverage. Thresholds check current, temperature and vibration. The observer baseline checks speed, current and thermal RMSE. The five-class evaluation distinguishes healthy, friction, imbalance, winding and sensor drift. Repeated windows overlap, scenarios share a deterministic load schedule, and the simulator encodes idealized fault signatures. High scores can reflect this simplicity. To test a research claim collect multiple real machines, split by machine and operating day, report false alarms per hour and confidence intervals, and evaluate mixed faults separately.

## MATLAB and Simulink

From the project root first run `make build/sim` and `./build/sim healthy > build/nominal.csv`. In MATLAB with Simulink installed run

```matlab
addpath('matlab')
r = ecu_replay('build/nominal.csv',true);
check_ecu_twin('build/nominal.csv')
file = build_ecu_twin('build/nominal.csv');
open_system(file)
```

The MATLAB function replays commands with RK4 and handles gaps. The builder embeds the 100 Hz zero-order-held drive voltage, generator resistance and fan request in the model workspace, then creates a four-state diagram using Fcn and Integrator blocks. It requires a continuous CSV starting from rest. The scope and logged states follow the order armature A, rad/s, case °C, fan fraction. Select a new output directory for each build. The MATLAB paths are independent nominal open-loop comparisons. Python also corrects its state using measurements. The CI check targets R2024b and compares final shaft speeds.
