"""Fit from source with disjoint synthetic machines. No untrusted model files."""

import json
from functools import lru_cache

import numpy as np
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)

from .data import SCENARIOS, simulate
from .twin import RAW, observe, windows

CLASSES = ("healthy", "drag", "imbalance", "winding", "bias")
TRAIN = tuple(
    int(i) for i in np.random.default_rng(712).choice(2**30, 16, replace=False)
)
TEST = tuple(int(i) for i in np.random.default_rng(816).choice(2**30, 8, replace=False))
RAW_COUNT = len(RAW)


def records(seeds, stress=False):
    for n, seed in enumerate(seeds):
        speed = (1450, 1650, 1800, 2000, 2150)[n % 5]
        if stress:
            speed = (1250, 1550, 1900, 2250)[n % 4]
        for name in CLASSES:
            d = simulate(name, seed, rpm=speed)
            if stress:
                # Post-acquisition perturbations only. No change to controller feedback.
                rng = np.random.default_rng(seed + 91)
                for key, offset, sigma in (
                    ("temp_c", 1, 0.22),
                    ("bus_a", 0.045, 0.024),
                    ("rpm", 8, 6),
                    ("accel_mg", 5, 8),
                ):
                    d[key] += rng.uniform(-offset, offset) + rng.normal(
                        0, sigma, len(d[key])
                    )
            ends, x = windows(d, observe(d))
            time = d["ms"][ends] / 1000
            # Every machine has the same healthy warm-up. Count that prefix once.
            mask = (
                (time >= (6 if stress else 7))
                if name != "healthy"
                else np.ones(len(time), bool)
            )
            yield name, time, x, mask


@lru_cache(maxsize=1)
def fit():
    inputs = []
    labels = []
    for label, _, features, keep in records(TRAIN):
        inputs.append(features[keep])
        labels.extend([label] * keep.sum())
    x = np.concatenate(inputs)

    def forest(a):
        return RandomForestClassifier(
            n_estimators=96,
            max_depth=13,
            min_samples_leaf=3,
            class_weight="balanced",
            random_state=7,
            n_jobs=1,
        ).fit(a, labels)

    normal = x[np.array(labels) == "healthy"]
    iso = IsolationForest(n_estimators=80, contamination=0.015, random_state=7).fit(
        normal
    )
    return forest(x[:, :RAW_COUNT]), forest(x), iso


def predict(x):
    if not len(x):
        return []
    _, clf, iso = fit()
    probs = clf.predict_proba(x)
    # Forest votes quantify agreement on synthetic training classes, not calibrated risk.
    anomaly = iso.decision_function(x)
    return [
        {
            "label": str(clf.classes_[p.argmax()]),
            "vote": round(float(p.max()), 3),
            "outlier": bool(a < 0),
            "margin": round(float(a), 4),
        }
        for p, a in zip(probs, anomaly)
    ]


def forecast(x, ends, ms):
    """Forecast an example 80 mg inspection limit. No conversion to component life."""
    if len(x) < 5 or not np.all(np.diff(ends[-5:]) == 50):
        return None
    y = x[-5:, 6]
    t = ms[ends[-5:]] / 1000
    slope, intercept = np.polyfit(t - t[-1], y, 1)
    error = np.sqrt(np.mean((slope * (t - t[-1]) + intercept - y) ** 2))
    if slope <= 2 or error > 2 or y[-1] >= 80:
        return None
    eta = (80 - intercept) / slope
    return round(float(eta), 2) if 0 < eta <= 10 else None


def evaluate(stress=False):
    raw, hybrid, _ = fit()
    truth = []
    preds = {k: [] for k in ["threshold", "observer", "raw_forest", "hybrid_forest"]}
    delays = {k: [] for k in CLASSES[1:]}
    for label, t, x, keep in records(TEST, stress):
        y = x[keep]
        truth.extend([label] * len(y))
        # Binary alarms, evaluated against any degradation.
        preds["threshold"].extend((y[:, 1] > 1.5) | (y[:, 2] > 41) | (y[:, 6] > 45))
        preds["observer"].extend(
            (y[:, RAW_COUNT + 3] > 55)
            | (y[:, RAW_COUNT + 4] > 0.09)
            | (y[:, RAW_COUNT + 5] > 1.2)
        )
        preds["raw_forest"].extend(raw.predict(y[:, :RAW_COUNT]) != "healthy")
        p = hybrid.predict(x)
        preds["hybrid_forest"].extend(p[keep])
        if label != "healthy":
            hit = (p == label) & (t >= 5)
            indices = np.flatnonzero(hit[1:] & hit[:-1])
            delays[label].append(
                round(t[indices[0] + 1] - 5, 2) if len(indices) else None
            )
    y = np.array(truth) != "healthy"
    result = {}
    for key, a in preds.items():
        state = np.array(a)
        if key == "hybrid_forest":
            state = state != "healthy"
        result[key] = {
            "precision": precision_score(y, state, zero_division=0),
            "recall": recall_score(y, state),
            "f1": f1_score(y, state),
            "false_alarm": state[~y].mean(),
        }
    hybrid_labels = preds["hybrid_forest"]
    return {
        "source": "Synthetic limited-domain benchmark. No field or HIL results.",
        "train_machines": len(TRAIN),
        "test_machines": len(TEST),
        "test_windows": len(y),
        "binary": result,
        "labels": CLASSES,
        "hybrid_accuracy": accuracy_score(truth, hybrid_labels),
        "hybrid_macro_f1": f1_score(truth, hybrid_labels, average="macro"),
        "confusion": confusion_matrix(truth, hybrid_labels, labels=CLASSES).tolist(),
        "delay_seconds": delays,
    }


def report(folder):
    folder.mkdir(parents=True, exist_ok=True)
    score = evaluate()
    score["shifted"] = evaluate(True)
    (folder / "benchmark.json").write_text(json.dumps(score, indent=2) + "\n")
    lines = [
        "# Native closed-loop validation",
        "",
        "These runs use the compiled firmware core and simulated CAN frames. No ESP32 or real motor was measured.",
        "",
        "| Scenario | First trip (s) | First mask | Final RPM | Max temp (°C) |",
        "|---|---:|---:|---:|---:|",
    ]
    for case in SCENARIOS:
        d = simulate(case)
        ids = np.flatnonzero(d["faults"])
        trip = f"{d['ms'][ids[0]] / 1000:.2f}" if len(ids) else "—"
        alarm = int(d["faults"][ids[0]]) if len(ids) else 0
        valid = d["valid"].astype(bool)
        maximum = d["temp_c"][valid].max()
        speed = d["rpm"][-1]
        lines.append(f"| {case} | {trip} | {alarm} | {speed:.0f} | {maximum:.1f} |")
    lines.extend(
        [
            "",
            "## Maintenance benchmark",
            "",
            f"Evaluated {score['test_windows']} windows from {len(TEST)} held-out simulated machines. A positive means any of the four progressive faults. Each entry is a fraction.",
            "",
            "| Detector | Precision | Recall | F1 | Healthy false alarm rate |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for name, values in score["binary"].items():
        lines.append(
            "| " + name + " | " + " | ".join(f"{v:.4f}" for v in values.values()) + " |"
        )
    lines.extend(
        [
            "",
            f"Five-class hybrid macro F1 was {score['hybrid_macro_f1']:.4f}. See [benchmark.json](benchmark.json) for per-run delays and the confusion matrix. The test seeds differ from training but both sets share the same simulator and load schedule. Overlapping windows are correlated. These numbers cannot establish performance on real equipment.",
            "",
        ]
    )
    lines.extend(
        [
            "## Stress test",
            "",
            "A second pass uses unseen speeds, measurement noise and offsets, and counts faults from 6 s instead of 7 s. Offsets are applied only to the recorded channels. See the reproducible definitions in lab/health.py.",
            "",
            "| Detector | Precision | Recall | F1 | Healthy false alarm rate |",
            "|---|---:|---:|---:|---:|",
        ]
    )
    for name, values in score["shifted"]["binary"].items():
        lines.append(
            "| " + name + " | " + " | ".join(f"{v:.4f}" for v in values.values()) + " |"
        )
    lines.extend(
        [
            "",
            f"Five-class macro F1 under shift was {score['shifted']['hybrid_macro_f1']:.4f}. Inspect the confusion matrix before trusting any advisory. A bench-trained model is required for deployment.",
            "",
        ]
    )
    (folder / "validation.md").write_text("\n".join(lines))
    return score
