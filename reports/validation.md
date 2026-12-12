# Native closed-loop validation

These runs use the compiled firmware core and simulated CAN frames. No ESP32 or real motor was measured.

| Scenario | First trip (s) | First mask | Final RPM | Max temp (°C) |
|---|---:|---:|---:|---:|
| healthy | — | 0 | 1800 | 33.6 |
| drag | — | 0 | 1800 | 42.8 |
| imbalance | — | 0 | 1800 | 33.6 |
| winding | — | 0 | 1800 | 35.5 |
| bias | — | 0 | 1800 | 43.5 |
| heat | 9.16 | 4 | 0 | 125.6 |
| fan | 9.81 | 32 | 0 | 75.3 |
| sensor | 5.00 | 2 | 0 | 27.4 |
| dropout | 5.04 | 1 | 0 | 27.5 |
| jam | 5.01 | 8 | 0 | 27.5 |
| brownout | 5.00 | 64 | 0 | 27.5 |

## Maintenance benchmark

Evaluated 1438 windows from 8 held-out simulated machines. A positive means any of the four progressive faults. Each entry is a fraction.

| Detector | Precision | Recall | F1 | Healthy false alarm rate |
|---|---:|---:|---:|---:|
| threshold | 1.0000 | 0.4807 | 0.6493 | 0.0000 |
| observer | 1.0000 | 0.7307 | 0.8444 | 0.0000 |
| raw_forest | 0.9906 | 0.9733 | 0.9819 | 0.0286 |
| hybrid_forest | 1.0000 | 1.0000 | 1.0000 | 0.0000 |

Five-class hybrid macro F1 was 1.0000. See [benchmark.json](benchmark.json) for per-run delays and the confusion matrix. The test seeds differ from training but both sets share the same simulator and load schedule. Overlapping windows are correlated. These numbers cannot establish performance on real equipment.

## Stress test

A second pass uses unseen speeds, measurement noise and offsets, and counts faults from 6 s instead of 7 s. Offsets are applied only to the recorded channels. See the reproducible definitions in lab/health.py.

| Detector | Precision | Recall | F1 | Healthy false alarm rate |
|---|---:|---:|---:|---:|
| threshold | 1.0000 | 0.4227 | 0.5943 | 0.0000 |
| observer | 1.0000 | 0.7049 | 0.8269 | 0.0000 |
| raw_forest | 0.9013 | 0.8802 | 0.8906 | 0.3190 |
| hybrid_forest | 1.0000 | 0.9748 | 0.9873 | 0.0000 |

Five-class macro F1 under shift was 0.9797. Inspect the confusion matrix before trusting any advisory. A bench-trained model is required for deployment.
