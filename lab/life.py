"""Supervised remaining life on complete, independent asset histories."""

import csv

import numpy as np
from sklearn.ensemble import RandomForestRegressor

COLUMNS = ("hours", "vibration_mg", "temp_c", "bus_a", "failed")


def synthetic(seed=340):
    """Illustrative wear histories, independent of the short controller demos."""
    rng = np.random.default_rng(seed)
    fleet = {}
    for i in range(60):
        life = int(rng.integers(55, 146)) * 10
        t = np.arange(0, life + 1, 10)
        damage = (t / life) ** rng.uniform(1.3, 2.3)
        vib = rng.uniform(10, 20) + 85 * damage + rng.normal(0, 2, len(t))
        heat = rng.uniform(25, 34) + 18 * damage + rng.normal(0, 0.8, len(t))
        amps = rng.uniform(0.8, 1.2) + 0.55 * damage + rng.normal(0, 0.03, len(t))
        fleet[f"demo-{i:02d}"] = np.column_stack((t, vib, heat, amps, t == life))
    return fleet


def read(path):
    units = {}
    with path.open() as f:
        reader = csv.DictReader(f)
        if set(reader.fieldnames or ()) != {"asset", *COLUMNS}:
            raise ValueError("Expected asset," + ",".join(COLUMNS))
        for row in reader:
            name = row["asset"].strip()
            if not name:
                raise ValueError("Blank asset ID")
            units.setdefault(name, []).append([float(row[k]) for k in COLUMNS])
    return {k: np.array(v) for k, v in units.items()}


def features(a, completed):
    if (
        len(a) < (7 if completed else 6)
        or not np.isfinite(a).all()
        or np.any(np.diff(a[:, 0]) <= 0)
        or a[0, 0] < 0
        or (a[:, 1] < 0).any()
        or np.any(a[:-1, 4] != 0)
        or a[-1, 4] != int(completed)
    ):
        raise ValueError(
            "Use increasing operating hours, finite readings and one terminal failure per training asset only"
        )
    # Exclude the terminal record. Every feature depends only on the current prefix.
    z = a[:-1] if completed else a
    avg = np.array([z[i - 5 : i + 1, 1:4].mean(0) for i in range(5, len(z))])
    slope = (z[5:, 1:4] - z[:-5, 1:4]) / (z[5:, 0] - z[:-5, 0])[:, None]
    return np.column_stack((z[5:, 0], avg, slope, avg - z[:3, 1:4].mean(0)))


def evaluate(train=None, live=None):
    units = read(train) if train else synthetic()
    if len(units) < 45:
        raise ValueError("Supply at least 45 completed, independent assets")
    names = sorted(units)
    np.random.default_rng(149).shuffle(names)
    m = len(names) // 5
    test, cal, fit = names[:m], names[m : 2 * m], names[2 * m :]
    x = {k: features(v, True) for k, v in units.items()}
    y = {k: v[-1, 0] - v[5:-1, 0] for k, v in units.items()}
    model = RandomForestRegressor(
        n_estimators=80, min_samples_leaf=5, random_state=75, n_jobs=2
    )
    model.fit(np.vstack([x[k] for k in fit]), np.hstack([y[k] for k in fit]))
    # Reserve entire machines for calibration. Score each by its worst error.
    err = {k: abs(model.predict(x[k]) - y[k]) for k in cal + test}
    radius = sorted(err[k].max() for k in cal)[int(np.ceil(0.9 * (m + 1))) - 1]
    predictions = {}
    if live:
        if not train:
            raise ValueError("Use your own completed histories with live assets")
        current = read(live)
        if not current or set(current) & set(names):
            raise ValueError("Require new, disjoint assets")
        for k, v in current.items():
            hours = float(model.predict(features(v, False)[-1:])[0])
            predictions[k] = {
                "estimate_h": round(hours, 2),
                "interval_h": [
                    round(max(0.0, hours - radius), 2),
                    round(hours + radius, 2),
                ],
            }
    return dict(
        source="CSV histories" if train else "Synthetic wear histories",
        fit_assets=len(fit),
        calibration_assets=m,
        test_assets=m,
        asset_mean_mae_h=round(float(np.mean([err[k].mean() for k in test])), 2),
        median_lifetime_baseline_mae_h=round(
            float(
                np.mean(
                    [
                        abs(
                            np.maximum(
                                0,
                                np.median([units[j][-1, 0] for j in fit]) - x[k][:, 0],
                            )
                            - y[k]
                        ).mean()
                        for k in test
                    ]
                )
            ),
            2,
        ),
        radius_h=round(float(radius), 2),
        test_assets_fully_covered=sum(bool(err[k].max() <= radius) for k in test),
        predictions=predictions,
        scope="90% target for exchangeable full histories. Results depend on failure definition and asset population. No stop or maintenance authority.",
    )
