# What the experiments establish

## Local language models

I/O path for `ask` with a local model enabled

1. Compute the status and advisory from the selected run. Retrieve up to three reviewed service notes. A latched trip restricts the notes to the associated faults. Explicit remaining-life questions route to M10 when there is no trip.
2. Pass the question, measurement summary and candidate sentences to a locally installed model on loopback. Require an excerpt key using [Ollama structured outputs](https://docs.ollama.com/capabilities/structured-outputs). Arbitrary text and unknown keys fail validation.
3. Display the selected sentence with its citation, or withhold a conflicting choice. Keep the full references and original evidence available. The assistant has no control path to the ECU.

| Recorded local run | Expected note selected | Multiple notes available | Withheld |
|---|---:|---:|---:|
| [Qwen2.5 0.5B](../reports/ollama.json) | 9/9 | 4/9 | 0 |
| [Qwen2.5 1.5B](../reports/ollama15.json) | 7/9 | 4/9 | 2 |

Each row used actual CPU inference with Ollama 0.40.22 and simulated ECU telemetry. The logs include prompts' questions, response keys, model digests, displayed excerpts, token counts and timing. Five cases offered one note each. The other four had multiple notes. This is a small regression test of the combined retrieval, routing and generation pipeline. The expected IDs test the topic only. The smaller model picked the correct drag note but its first sentence alone does not explain the current rise. There is no evidence of independent diagnostic accuracy or general superiority. An initial confusion between vibration thresholds and lifetime motivated the explicit M10 rule. Keep a qualified person in the loop.

Reproduce with Ollama installed locally and cloud features disabled in the serving process. Use installed local weights only. The application never pulls models. The explicit pull commands below require internet and disk space. Use synthetic data when testing. The CLI sends the question and numerical summary to the local server.

```bash
make build/sim
# Terminal 1, with any previous Ollama process stopped
OLLAMA_NO_CLOUD=1 OLLAMA_HOST=127.0.0.1:11434 ollama serve

# Terminal 2
ollama pull qwen2.5:0.5b
ollama pull qwen2.5:1.5b
python -m lab llm-check --ollama qwen2.5:0.5b
python -m lab llm-check --ollama qwen2.5:1.5b
python -m lab ask "Why did telemetry stop?" --case dropout --ollama qwen2.5:0.5b
```

Model tags can change. Compare digests before comparing results. Ordinary CI uses doubles for error paths so the dashboard and tests work offline.

## External bearing experiment

The [XJTU-SY dataset authors](https://github.com/WangBiaoXJTU/xjtu-sy-bearing-datasets) provide 15 accelerated run-to-failure bearing histories. Credit goes to Xi’an Jiaotong University and Changxing Sumyoung Technology. See Biao Wang, Yaguo Lei, Naipeng Li and Ningbo Li, [A Hybrid Prognostics Approach for Estimating Remaining Useful Life of Rolling Element Bearings](https://doi.org/10.1109/TR.2018.2882682), IEEE Transactions on Reliability 69(1), 401–412, 2020.

The [machine-readable results](../reports/bearings.json) contain per-bearing errors and decimated AC RMS traces. The Maintenance tab shows both acceleration axes. The archive and weights are external to this repository. Reproduce with Python 3.12 and scikit-learn 1.8.0 using the [CSV mirror](https://www.kaggle.com/datasets/mohitshrama/xjtu-sy-bearing-dataset-22). The ZIP requires about 5.5 GB. If the mirror requires sign-in, download its archive manually to the same path.

```bash
mkdir -p build
curl -fL https://www.kaggle.com/api/v1/datasets/download/mohitshrama/xjtu-sy-bearing-dataset-22 -o build/xjtu.zip
python -m lab bearings build/xjtu.zip > build/bearings.json
```

The loader verifies SHA-256 before opening any member. It processes 9,216 recordings, each with 32,768 pairs of acceleration values. Each file represents a 1.28 s snapshot every minute. Subtract the mean per channel and compute RMS, crest factor and Pearson kurtosis. Use the same causal trend and asset-weighted forest code as the synthetic experiment, fitted separately with operating frequency. Include only information up to the current snapshot. Use the sixth snapshot through the penultimate one for predictions. The final record defines the time target. It is visible in the trace for context.

Train on 14 whole bearings per fold. For the held-out bearing compare errors against the median lifetime of the other four bearings under the same condition, less elapsed minutes and clipped at zero. Each bearing contributes equally to the overall mean.

| Statistic | Result |
|---|---:|
| Mean absolute error, ensemble | 386.59 min |
| Mean absolute error, matched baseline | 465.67 min |
| Bearings with lower error than baseline | 7 of 15 |
| Largest ensemble error, Bearing3_3 | 1,687.87 min |

The mean improvement depends heavily on long runs and Bearing3_5. The model loses on all five bearings at 35 Hz. For Bearing3_4 the baseline wins by over 760 min. This is a small cross-validation study with correlated folds and no separately calibrated uncertainty interval. These external bearings cannot validate the synthetic lifetime bands or a new 6 V motor. The 100 Hz recorder cannot reproduce this dataset's high-frequency measurements.

## Remaining-life intervals

Run `python -m lab life --audit` for the same synthetic histories, two additional populations and a baseline that uses only median training lifetime and elapsed operating hours. The 36 training, 12 calibration and 12 original test histories share no assets. The original test and the 300-unit audit were examined during development. The last row below provides the subsequent check on a fresh seed. All draws use the same wear generator and sampling cadence.

| Experiment | Entire histories covered | Mean absolute error | Mean band width | Conflicting histories |
|---|---:|---:|---:|---:|
| [Original forest](../reports/life-v1.json) | 8/12 | 114.40 h | Fixed radius 521.40 h before clipping | — |
| [First revision](../reports/life-v2.json) | 11/12 | 93.39 h | 936.53 h | — |
| [Revised bands](../reports/life.json) | 12/12 | 93.39 h | 890.06 h | 0 |
| Extra sample, seed 20261213 | 298/300 | 88.45 h | 868.19 h | 2 |
| Fresh sample, seed 20261214 | 993/1,000 | 86.81 h | 879.48 h | 6 |

The target is 90% **whole-history** coverage. Every prediction from observation six through the last pre-failure record must cover its true remaining hours for that history to count. Average metrics weight each machine equally. The new forest learns from changes, short and long averages, age and slopes over observed prefixes. It never sees a terminal record as an input. The comparison uses identical asset assignments on the original test.

1. Use the standard deviation across trees with a lower bound of 1% of median training life. In six training-only folds, reducing the earlier 5% floor particularly helped late in life. Recalibrate after changing that floor. The maximum absolute residual divided by its local scale gives one score per calibration asset.
2. Choose rank `ceil(0.90 × (n + 1))` from the sorted scores. With just 12 calibration units this is the maximum. Multiply the current scale by this value and form a symmetric band around the tree mean, clipped to nonnegative life.
3. Convert each band to absolute failure hours by adding elapsed hours. Intersect the intervals seen so far and exclude time already survived. If the actual failure time lies in every original band, this intersection still contains it. Include the point estimate in the returned interval, staying inside the current original band.
4. If the intersection is empty, withhold the active prediction and flag a conflict. The audit counts affected histories as misses. It keeps the raw point error and unrefined width for these rows so abstaining does not improve the averages.

The final band narrows from 1,004.54 h before the sequential step to 890.06 h on average. In the last fifth of the original trajectories its width averages 182.40 h and point error averages 10.38 h. The large overall widths and high coverage relative to the target indicate conservative intervals. These results rely on comparable, independent complete histories with consistent operating-hour counters and failure definitions. A new motor, a repair or a changed duty cycle can break those assumptions. The 12/12 result is not a field reliability guarantee.
