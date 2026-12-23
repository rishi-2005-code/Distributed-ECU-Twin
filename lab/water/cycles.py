"""Measured, fixed-duty hydraulic cycles. Kept separate from the P1 water model."""

import hashlib
import zipfile

import numpy as np
from sklearn.ensemble import ExtraTreesClassifier, ExtraTreesRegressor
from sklearn.metrics import confusion_matrix, f1_score, mean_absolute_error
from sklearn.model_selection import LeaveOneGroupOut

from ..hydraulics import DIGEST

LABELS = ("None", "Weak", "Severe")


def features(a):
    """Fixed-length phase features. Fit no population statistics across folds."""
    if a.ndim != 2 or not a.shape[0] or a.shape[1] % 30 or not np.isfinite(a).all():
        raise ValueError("Use complete finite cycles")
    phases = a.reshape(len(a), 30, -1)
    levels = phases.mean(axis=2)
    return np.column_stack([levels, phases.std(axis=2), np.diff(levels, axis=1)])


def load(path):
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Unexpected source")
    with zipfile.ZipFile(path) as z:

        def read(name):
            with z.open(name + ".txt") as f:
                return np.loadtxt(f)

        profile = read("profile").astype(int)
        power = features(read("EPS1"))
        flow = read("FS1")
        fused = np.column_stack(
            [
                power,
                features(flow),
                *[features(read(name)) for name in ("PS1", "VS1", "TS1")],
            ]
        )
    return power, fused, flow.mean(axis=1), profile[:, 2], profile[:, 0]


def fit(x, y, regression=False):
    model = ExtraTreesRegressor if regression else ExtraTreesClassifier
    return model(n_estimators=100, min_samples_leaf=3, random_state=31, n_jobs=2).fit(
        x, y
    )


def evaluate(path):
    power, fused, flow, y, groups = load(path)
    predicted = np.zeros_like(flow)
    median = np.zeros_like(flow)
    modes = {"power": power, "combined": fused}
    out = {k: np.empty_like(y) for k in modes}

    def score(ids):
        return dict(
            cycles=int(len(ids)),
            leakage_macro_f1={
                k: round(
                    float(
                        f1_score(
                            y[ids],
                            v[ids],
                            average="macro",
                            labels=[0, 1, 2],
                            zero_division=0,
                        )
                    ),
                    4,
                )
                for k, v in out.items()
            },
            power_flow_mae_lpm=round(
                float(mean_absolute_error(flow[ids], predicted[ids])), 4
            ),
            median_flow_mae_lpm=round(
                float(mean_absolute_error(flow[ids], median[ids])), 4
            ),
        )

    folds = []
    for train, test in LeaveOneGroupOut().split(power, y, groups):
        for k, x in modes.items():
            out[k][test] = fit(x[train], y[train]).predict(x[test])
        predicted[test] = fit(power[train], flow[train], True).predict(power[test])
        median[test] = np.median(flow[train])
        folds.append(dict(held_cooler_pct=int(groups[test[0]]), **score(test)))
    return dict(
        dataset="UCI 447 • hydraulic test rig",
        source="https://doi.org/10.24432/C5CW21",
        sha256=DIGEST,
        inputs=dict(power=["EPS1"], combined=["EPS1", "FS1", "PS1", "VS1", "TS1"]),
        target="Internal pump leakage",
        labels=LABELS,
        folds=folds,
        overall=score(np.arange(len(y))),
        confusion_actual_by_prediction={
            k: confusion_matrix(y, v).tolist() for k, v in out.items()
        },
        limits="One oil rig. Cooler condition held out. Flow regression uses only motor power. No water pump, field or lifetime validation.",
    )


def predict(path, watts):
    if not isinstance(watts, list) or len(watts) != 6000:
        raise ValueError("Need one 60 s cycle at 100 Hz")
    point = features(np.array([watts], dtype=float))
    power, _, flow, y, _ = load(path)
    if np.any(
        (point[:, :30] < power[:, :30].min(0)) | (point[:, :30] > power[:, :30].max(0))
    ):
        return dict(state="Withheld", reason="Outside phase calibration")
    return dict(
        state="UCI apparatus only",
        leakage=LABELS[fit(power, y).predict(point)[0]],
        mean_lpm=round(float(fit(power, flow, True).predict(point)[0]), 4),
    )
