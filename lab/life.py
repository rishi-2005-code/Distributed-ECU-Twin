"""Supervised remaining life on complete, independent asset histories."""

import csv
import math
from hashlib import sha256

import numpy as np
from sklearn.ensemble import ExtraTreesRegressor

COLUMNS = ("hours", "vibration_mg", "temp_c", "bus_a", "failed")


def synthetic(seed=340, count=60):
    """Illustrative wear histories, independent of the short controller demos."""
    rng = np.random.default_rng(seed)
    fleet = {}
    for i in range(count):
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
    return trends(z[:, 0], z[:, 1:4])


def trends(t, channels):
    """Use only the prefix ending at each measurement."""
    sums = np.vstack([np.zeros(channels.shape[1]), np.cumsum(channels, axis=0)])
    idx = np.arange(5, len(t))
    start = channels[:3].mean(0)

    def recent(width):
        left = np.maximum(0, idx + 1 - width)
        return (sums[idx + 1] - sums[left]) / (idx + 1 - left)[:, None]

    short = recent(6)
    long = recent(18)
    prefix = sums[idx + 1] / (idx + 1)[:, None]
    delta = short - start
    return np.column_stack(
        [
            t[idx],
            short,
            delta,
            long - start,
            short - long,
            short - prefix,
            delta / (t[idx] - t[0])[:, None],
        ]
    )


def fit_forest(x, y, train):
    """Give each machine the same total weight despite different lifetimes."""
    values = np.vstack([x[k] for k in train])
    truth = np.concatenate([y[k] for k in train])
    weights = np.concatenate([np.full(len(y[k]), 1.0 / len(y[k])) for k in train])
    return ExtraTreesRegressor(
        n_estimators=96,
        min_samples_leaf=5,
        max_features=0.75,
        random_state=75,
        n_jobs=2,
    ).fit(values, truth, sample_weight=weights)


def forecast(model, x, floor):
    votes = np.array([tree.predict(x) for tree in model.estimators_])
    return votes.mean(0), np.maximum(floor, votes.std(0))


def quantile(scores, target=0.90):
    rank = math.ceil((len(scores) + 1) * target)
    if rank > len(scores) or target <= 0:
        raise ValueError("Too few calibration assets")
    return float(sorted(scores)[rank - 1])


def bands(mean, scale, q):
    return np.maximum(0, mean - scale * q), mean + scale * q


def refine(t, mean, scale, q):
    """Consecutive prefixes refer to the same absolute failure hour."""
    lower, upper = bands(mean, scale, q)
    # Only use earlier/current readings and the fact that the asset is alive.
    start = np.maximum(0, np.maximum.accumulate(t + lower) - t)
    end = np.minimum.accumulate(t + upper) - t
    conflict = start > end
    # Preserve the unchanged point predictor. Never expand past its original band.
    # When the intersection is empty, retain the original width for scoring only.
    lo = np.where(conflict, lower, np.minimum(mean, np.maximum(lower, start)))
    hi = np.where(conflict, upper, np.maximum(mean, np.minimum(upper, end)))
    return lo, hi, conflict


def summarize(data, q, median):
    errors = []
    widths = []
    raw_widths = []
    final_widths = []
    conflicts = []
    baseline = []
    covered = []
    snapshots = []
    last = []
    for t, y, mean, scale in data:
        original_lo, original_hi = bands(mean, scale, q)
        lo, hi, conflict = refine(t, mean, scale, q)
        raw_widths.append((original_hi - original_lo).mean())
        final_widths.append((hi - lo)[-max(1, len(y) // 5) :].mean())
        conflicts.append(bool(conflict.any()))
        error = np.abs(y - mean)
        errors.append(error.mean())
        baseline.append(np.abs(np.maximum(0, median - t) - y).mean())
        widths.append((hi - lo).mean())
        hit = (lo <= y) & (y <= hi) & ~conflict
        covered.append(bool(hit.all()))
        snapshots.append(hit.mean())
        last.append(error[-max(1, len(error) // 5) :].mean())
    return dict(
        test_assets=len(covered),
        test_assets_fully_covered=sum(covered),
        asset_mean_mae_h=round(float(np.mean(errors)), 2),
        median_lifetime_baseline_mae_h=round(float(np.mean(baseline)), 2),
        final_fifth_mae_h=round(float(np.mean(last)), 2),
        mean_interval_width_h=round(float(np.mean(widths)), 2),
        mean_width_before_refinement_h=round(float(np.mean(raw_widths)), 2),
        final_fifth_width_h=round(float(np.mean(final_widths)), 2),
        assets_with_conflict=sum(conflicts),
        complete_coverage=round(float(np.mean(covered)), 4),
        mean_point_coverage=round(float(np.mean(snapshots)), 4),
    )


def split(units):
    if len(units) < 45:
        raise ValueError("Supply at least 45 completed, independent assets")
    names = sorted(units)
    np.random.default_rng(149).shuffle(names)
    m = len(names) // 5
    return names[2 * m :], names[m : 2 * m], names[:m]


def evaluate(train=None, live=None, *, audit=False):
    if live and not train:
        raise ValueError("Use your own completed histories with live assets")
    if audit and train:
        raise ValueError("Synthetic audit cannot be mixed with field data")
    units = read(train) if train else synthetic()
    fit, cal, test = split(units)
    current = read(live) if live else {}
    if live and (not current or set(current) & set(units)):
        raise ValueError("Require new, disjoint assets")
    digests = set()
    for a in [*units.values(), *current.values()]:
        h = sha256(a.tobytes()).digest()
        if h in digests:
            raise ValueError("Duplicate asset history")
        digests.add(h)
    x = {k: features(v, True) for k, v in units.items()}
    y = {k: v[-1, 0] - v[5:-1, 0] for k, v in units.items()}
    model = fit_forest(x, y, fit)
    median = float(np.median([units[k][-1, 0] for k in fit]))
    floor = 0.01 * median

    def predict_many(items):
        means, scales = forecast(model, np.vstack([row[0] for row in items]), floor)
        offset = 0
        for X, Y in items:
            end = offset + len(X)
            yield (X[:, 0], Y, means[offset:end], scales[offset:end])
            offset = end

    # One score per whole machine. The test set never enters calibration.
    scores = [
        np.max(np.abs(target - mean) / scale)
        for _, target, mean, scale in predict_many([(x[k], y[k]) for k in cal])
    ]
    q = quantile(scores)
    result = summarize(predict_many([(x[k], y[k]) for k in test]), q, median)
    predictions = {}
    for k, v in current.items():
        live_x = features(v, False)
        m, s = forecast(model, live_x, floor)
        lo, hi, conflict = refine(live_x[:, 0], m, s, q)
        if conflict[-1]:
            predictions[k] = dict(
                estimate_h=None,
                interval_h=None,
                warning="No consistent failure hour. Review the history.",
            )
        else:
            predictions[k] = {
                "estimate_h": round(float(m[-1]), 2),
                "interval_h": [round(float(lo[-1]), 2), round(float(hi[-1]), 2)],
            }
    result.update(
        source="CSV histories" if train else "Synthetic wear histories",
        fit_assets=len(fit),
        calibration_assets=len(cal),
        target=0.9,
        scale_multiplier=round(q, 5),
        scale_floor_h=round(floor, 3),
        predictions=predictions,
        scope="Whole-asset split. Target coverage assumes exchangeable full histories and matched sampling. No stop or service authority.",
    )
    if audit:

        def row(a):
            return features(a, True), a[-1, 0] - a[5:-1, 0]

        extra = synthetic(20261213, 300)
        result["independent_audit"] = dict(
            seed=20261213,
            **summarize(predict_many([row(a) for a in extra.values()]), q, median),
        )
        confirmation = synthetic(20261214, 1000)
        result["confirmation"] = dict(
            seed=20261214,
            **summarize(
                predict_many([row(a) for a in confirmation.values()]), q, median
            ),
        )
    return result
