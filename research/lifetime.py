"""Train on independent histories. All inputs stop at the forecast origin."""

import copy
import hashlib
import math

import numpy as np
import torch
from sksurv.ensemble import RandomSurvivalForest
from sksurv.util import Surv
from torch import nn

from lab import life
from lab.fleet.analysis import HORIZONS

WINDOW = 8
CHANNELS = life.COLUMNS[:-1]


def samples(units):
    seen = set()
    data = {}
    for key, a in units.items():
        if len(a) < WINDOW + 2:
            raise ValueError("Need at least ten observations per machine")
        digest = hashlib.sha256(a[:, :4].tobytes()).digest()
        if digest in seen:
            raise ValueError("Duplicate history")
        seen.add(digest)
        event = bool(a[-1, 4])
        life.features(a, event)
        idx = np.arange(WINDOW - 1, len(a) - 1)
        x = np.stack([a[i - WINDOW + 1 : i + 1, :4] for i in idx])
        data[key] = (x, a[-1, 0] - a[idx, 0], event)
    return data


class Fusion(nn.Module):
    """Reduced temporal fusion encoder for a single horizon and observed variables only."""

    def __init__(self, width):
        super().__init__()
        self.select = nn.Sequential(
            nn.Linear(4, width), nn.ELU(), nn.Linear(width, 4), nn.Softmax(-1)
        )
        self.embed = nn.ModuleList(nn.Linear(1, width) for _ in CHANNELS)
        self.local = nn.LSTM(width, width, batch_first=True)
        self.attn = nn.MultiheadAttention(width, 4, batch_first=True)
        self.gate = nn.Sequential(nn.Linear(width, width * 2), nn.GLU())
        self.norm = nn.LayerNorm(width)

    def forward(self, x):
        z = sum(
            w * layer(v)
            for layer, w, v in zip(
                self.embed, self.select(x).split(1, -1), x.split(1, -1)
            )
        )
        out, _ = self.local(z)
        q = out[:, -1:]
        att, _ = self.attn(q, out, out, need_weights=False)
        return self.norm(q + self.gate(att))[:, 0]


class Net(nn.Module):
    def __init__(self, kind):
        super().__init__()
        self.temporal = kind == "fusion"
        width = 32
        self.encoder = (
            Fusion(width)
            if self.temporal
            else getattr(nn, kind)(4, width, batch_first=True)
        )
        self.head = nn.Sequential(
            nn.Linear(width, 16), nn.SiLU(), nn.Linear(16, 1), nn.Softplus()
        )

    def forward(self, x):
        y = self.encoder(x)
        return self.head(y if self.temporal else y[0][:, -1])[:, 0]


def loss(pred, y, event, weights):
    # Censored rows provide only a lower bound. One asset has one vote.
    error = pred - y
    return (
        weights * torch.where(event, error, error.clamp_max(0)).square()
    ).sum() / weights.sum()


def fit(kind, data, train, valid, epochs, seed):
    torch.manual_seed(seed)
    model = Net(kind)
    opt = torch.optim.AdamW(model.parameters(), lr=0.006)

    def pack(names):
        series = [data[k] for k in names]
        return (
            torch.cat([x for x, y, c in series]),
            torch.cat([y for x, y, c in series]),
            torch.cat([torch.full_like(y, c, dtype=torch.bool) for x, y, c in series]),
            torch.cat([torch.full_like(y, 1 / len(y)) for x, y, c in series]),
        )

    x, y, e, w = pack(train)
    val = pack(valid)
    # Adjacent windows on one machine should agree on the terminal hour.
    pairs = torch.ones(len(y) - 1, dtype=torch.bool)
    pairs[np.cumsum([len(data[k][1]) for k in train])[:-1] - 1] = False
    best = math.inf
    state = None
    for _ in range(epochs):
        model.train()
        opt.zero_grad()
        pred = model(x)
        consistency = (torch.diff(pred - y)[pairs]).square().mean()
        total = loss(pred, y, e, w) + 0.2 * consistency
        total.backward()
        nn.utils.clip_grad_norm_(model.parameters(), 2)
        opt.step()
        model.eval()
        with torch.no_grad():
            score = loss(model(val[0]), *val[1:]).item()
            if score < best:
                state = copy.deepcopy(model.state_dict())
                best = score
    if state is None:
        raise ValueError("Non-finite validation loss")
    model.load_state_dict(state)
    return model.eval()


def forest(data, train, test):
    """One fixed eighth-reading landmark per asset, no repeated exits."""

    def table(keys):
        return (
            np.stack([data[k][0][0].ravel() for k in keys]),
            np.array([data[k][1][0] for k in keys]),
            np.array([data[k][2] for k in keys]),
        )

    x, t, e = table(train)
    z, y, event = table(test)
    rf = RandomSurvivalForest(
        n_estimators=128, min_samples_leaf=4, random_state=68, n_jobs=1
    )
    rf.fit(x, Surv.from_arrays(e, t))
    surv = rf.predict_survival_function(z)
    results = {}
    for h in HORIZONS:
        known = event | (y >= h)
        if (t >= h).sum() < 5 or not known.any():
            results[str(h)] = None
            continue
        pred = np.array([1 - f(h) for f in surv])
        truth = (y <= h) & event
        results[str(h)] = dict(
            evaluable=int(known.sum()),
            failures=int(truth.sum()),
            observed_brier=round(float(np.mean((pred[known] - truth[known]) ** 2)), 5),
        )
    return results


def explain(predict, x):
    """Exact four-group Shapley values against the training-mean reference."""
    mask = torch.tensor(
        [[(i >> j) & 1 for j in range(4)] for i in range(16)], dtype=x.dtype
    )
    f = predict(x[None, :, :] * mask[:, None, :]).double().tolist()
    terms = {}
    for j, name in enumerate(CHANNELS):
        bit = 1 << j
        terms[name] = round(
            sum(
                (f[i | bit] - f[i]) / (4 * math.comb(3, i.bit_count()))
                for i in range(16)
                if not i & bit
            ),
            4,
        )
    return dict(
        reference_h=round(f[0], 4), prediction_h=round(f[-1], 4), contributions_h=terms
    )


def run(path=None, epochs=55):
    if not 1 <= epochs <= 500:
        raise ValueError("Use 1–500 epochs")
    torch.set_num_threads(2)
    units = life.read(path) if path else life.synthetic()
    train, valid, test = life.split(units)
    raw = samples(units)
    for keys in (train, valid, test):
        if sum(raw[k][2] for k in keys) < 3:
            raise ValueError("Each partition needs at least three observed failures")
    x = np.concatenate([raw[k][0] for k in train])
    center = x.mean((0, 1))
    sd = x.std((0, 1)).clip(1e-6)
    scale = float(np.median([raw[k][1][0] for k in train if raw[k][2]]))
    data = {
        k: (
            torch.tensor((x - center) / sd, dtype=torch.float32),
            torch.tensor(y / scale, dtype=torch.float32),
            c,
        )
        for k, (x, y, c) in raw.items()
    }
    models = {
        name: fit(name, data, train, valid, epochs, i + 41)
        for i, name in enumerate(("GRU", "LSTM", "fusion"))
    }
    # Compare the existing lifetime regressor at identical forecast origins.
    # Its trend features use all available prefix history. It needs completed runs.
    completed = [k for k in train if raw[k][2]]
    baseline = life.fit_forest(
        {k: life.features(units[k], True) for k in completed},
        {k: units[k][-1, 0] - units[k][5:-1, 0] for k in completed},
        completed,
    )
    baseline_errors = []
    with torch.no_grad():

        def votes(x):
            return torch.stack([m(x) for m in models.values()]) * scale

        errors = []
        spreads = []
        for k in test:
            a, b, event = data[k]
            if not event:
                continue
            yhat = votes(a)
            previous = baseline.predict(life.features(units[k], True)[WINDOW - 6 :])
            baseline_errors.append(float(np.mean(np.abs(raw[k][1] - previous))))
            estimates = torch.cat([yhat, yhat.mean(0, keepdim=True)])
            errors.append((estimates - b * scale).abs().mean(1).tolist())
            spreads.append(yhat.std(0).mean().item())
        example = explain(lambda x: votes(x).mean(0), data[test[0]][0][0])
    return dict(
        source="user histories" if path else "synthetic",
        epochs=epochs,
        counts=dict(
            train=len(train),
            validation=len(valid),
            test=len(test),
            test_failures=len(errors),
        ),
        existing_forest_matched_mae_h=round(float(np.mean(baseline_errors)), 3),
        macro_mae_h={
            key: round(float(v), 3)
            for key, v in zip([*models, "ensemble"], np.mean(errors, axis=0))
        },
        mean_member_spread_h=round(float(np.mean(spreads)), 3),
        eighth_observation_attribution=example,
        survival_forest_at_eighth_observation=forest(raw, train, test),
        warning="Research only. Spread is disagreement, not a confidence interval. Brier scores exclude unknown outcomes.",
    )
