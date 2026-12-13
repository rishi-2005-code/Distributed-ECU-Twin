"""Separate measured-data experiment on UCI 447. No download at import or dashboard use."""

import hashlib
import urllib.request
import zipfile

import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import confusion_matrix, f1_score
from sklearn.model_selection import LeaveOneGroupOut

URL = "https://archive.ics.uci.edu/static/public/447/condition+monitoring+of+hydraulic+systems.zip"
DIGEST = "24128aad2ee45eea7e6b63ebbd9992cdf25d0483a2cebefbfc13bc69079af1f2"


def evaluate_uci(path, download=False):
    if download and not path.exists():
        path.parent.mkdir(exist_ok=True, parents=True)
        with urllib.request.urlopen(URL, timeout=150) as r:
            data = r.read(80000000)
        if hashlib.sha256(data).hexdigest() != DIGEST:
            raise ValueError("Archive digest mismatch")
        path.write_bytes(data)
    if hashlib.sha256(path.read_bytes()).hexdigest() != DIGEST:
        raise ValueError("Archive digest mismatch")
    channels = ("EPS1", "FS1", "PS1", "TS1", "VS1")
    features = []
    with zipfile.ZipFile(path) as z:
        with z.open("profile.txt") as f:
            conditions = np.loadtxt(f, dtype=int)
        for channel in channels:
            with z.open(channel + ".txt") as f:
                a = np.loadtxt(f, dtype=np.float32)
            # Each recording is a complete 60-second cycle. Keep ten phase means.
            features.extend(
                [a.mean(axis=1), a.std(axis=1), a.min(axis=1), a.max(axis=1)]
            )
            features.extend(a.reshape(len(a), 10, -1).mean(axis=2).T)
    X = np.array(features).T
    y = conditions[:, 2]
    group = conditions[:, 0]
    predictions = np.full(len(y), -1)
    runs = []
    for train, test in LeaveOneGroupOut().split(X, y, group):
        classifier = RandomForestClassifier(
            n_estimators=160,
            class_weight="balanced",
            min_samples_leaf=3,
            random_state=503,
            n_jobs=2,
        )
        predictions[test] = classifier.fit(X[train], y[train]).predict(X[test])
        runs.append(
            {
                "unseen_cooler_pct": int(group[test[0]]),
                "cycles": len(test),
                "macro_f1": round(
                    float(f1_score(y[test], predictions[test], average="macro")), 5
                ),
            }
        )
    return {
        "dataset": "UCI 447, measured hydraulic rig",
        "source": "https://archive.ics.uci.edu/dataset/447/condition+monitoring+of+hydraulic+systems",
        "sha256": DIGEST,
        "target": "Internal pump leakage",
        "classes": ["none", "weak", "severe"],
        "channels": channels,
        "cycles": len(y),
        "folds": runs,
        "macro_f1": round(float(f1_score(y, predictions, average="macro")), 5),
        "confusion": confusion_matrix(y, predictions).tolist(),
        "limits": "Each test uses a held-out cooler condition on one rig. No transfer to DC motors, other pumps or remaining-life estimates has been established.",
    }
