"""Machine-disjoint uncertainty audit on the existing XJTU-SY bearing experiment."""

import argparse
import csv
import json
import tempfile
from pathlib import Path

import numpy as np

from lab.bearings import SHA256, extract
from lab.data import ROOT
from lab.life import fit_forest, trends
from lab.pilot.sensing import calibrate
from lab.works.lifetime import relative_interval


def evaluate(archive=None):
    source = json.loads((ROOT / "reports/bearings.json").read_text())
    if source["archive_sha256"] != SHA256:
        raise ValueError("Unexpected external data source")
    units = extract(archive) if archive else None
    names = sorted(r["bearing"] for r in source["folds"])
    lengths = {r["bearing"]: r["snapshots"] - 1 for r in source["folds"]}
    train = [k for k in names if k.endswith("_1")]
    if units:
        features = {}
        target = {}
        for k in names:
            t = np.arange(len(units[k])) / 60
            features[k] = np.column_stack(
                [
                    trends(t[:-1], units[k][:-1]),
                    np.full(len(t) - 6, 35 + 2.5 * (int(k[7]) - 1)),
                ]
            )
            target[k] = t[-1] - t[5:-1]
        model = fit_forest(features, target, train)
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "holdout.csv"
        with path.open("w", newline="") as stream:
            out = csv.writer(stream)
            out.writerow(
                ["asset", "family", "partition", "hours", "forecast_h", "failure_h"]
            )
            for k in names:
                if k in train:
                    continue
                part = "test" if k.endswith("_5") else "calibration"
                end = lengths[k] / 60
                age = np.arange(5, lengths[k]) / 60
                prediction = (
                    model.predict(features[k])
                    if units
                    else np.maximum(0, lengths[k[:8] + "_1"] / 60 - age)
                )
                for t, p in zip(age, prediction, strict=True):
                    out.writerow([k, "XJTU-SY", part, t, p, end])
        report = calibrate(path)
    report.update(
        relative=relative_interval(lengths),
        source=source["source"],
        archive_sha256=SHA256,
        model="Prefix vibration forest"
        if units
        else "Duration of first training unit at matched speed and load, less elapsed time",
        training=train,
        calibration_assets=[k for k in names if k[-1] in "234"],
        test_assets=[k for k in names if k.endswith("_5")],
        scope="Measured external bearing lifetimes. Endpoint is last recording. Each test asset must be covered at every minute from minute five until the endpoint. Calibration pools three regimes. Three test assets cannot establish field coverage. No release decision.",
    )
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--archive", type=Path)
    print(json.dumps(evaluate(p.parse_args().archive), indent=2))
