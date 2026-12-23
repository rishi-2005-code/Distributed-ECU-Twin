"""Train the two networks, simulate federated rounds and export portable inference."""

import argparse
import hashlib
import json
import re
from pathlib import Path

import numpy as np
import torch
from torch import nn

from lab.neuro import graph as g

torch.set_num_threads(1)


def tensor(x):
    return torch.as_tensor(np.array(x), dtype=torch.float32)


class Graph(nn.Module):
    def __init__(self):
        super().__init__()
        self.register_buffer("up", tensor(g.UP), persistent=False)
        self.register_buffer("down", tensor(g.DOWN), persistent=False)
        self.g1 = nn.Linear(42, 24)
        self.g2 = nn.Linear(72, 16)
        self.root = nn.Linear(64, len(g.CAUSES))
        self.forecast = nn.Linear(16, 1)

    def forward(self, x):
        for layer in (self.g1, self.g2):
            x = torch.relu(layer(torch.cat([x, self.up @ x, self.down @ x], dim=-1)))
        return self.root(x.flatten(1)), self.forecast(x).squeeze(-1)


def samples(seed, n, offset=0):
    rng = np.random.default_rng(seed)
    ids = rng.permutation(np.arange(n) % len(g.MASKS))
    cases = [
        (
            g.MASKS[i],
            int(rng.integers(30, 1320)),
            int(rng.integers(15, 160)),
            round(float(rng.uniform(6 + offset, 11 + offset)), 4),
            int(rng.integers(0, 5001)),
            int(rng.integers(0, 3)),
        )
        for i in ids
    ]
    w = g.batch(cases)
    return (
        tensor([g.features(z) for z in w]),
        torch.tensor(ids),
        tensor([g.targets(z) for z in w]),
    )


def params(model):
    return {k: v.detach().numpy().tolist() for k, v in model.state_dict().items()}


def state(values):
    m = Graph()
    if set(values) != set(m.state_dict()):
        raise ValueError("Unexpected model keys")
    for k, v in m.state_dict().items():
        z = tensor(values[k])
        if z.shape != v.shape or not torch.isfinite(z).all() or z.abs().max() > 20:
            raise ValueError("Invalid weights")
    m.load_state_dict({k: tensor(v) for k, v in values.items()})
    return m


def fingerprint(w):
    return hashlib.sha256(
        json.dumps(w, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def local(base, site, records, steps=16):
    model = state(base)
    x, y, z = records
    if (
        not re.fullmatch("[A-Za-z0-9_.-]{1,48}", site)
        or not 8 <= len(x) <= 100000
        or x.shape != (len(x), 4, 14)
        or z.shape != (len(x), 4)
        or y.shape != (len(x),)
        or not torch.isfinite(x).all()
        or y.min() < 0
        or y.max() >= 8
        or not ((z == 0) | (z == 1)).all()
    ):
        raise ValueError("Invalid local records")
    opt = torch.optim.Adam(model.parameters(), lr=0.009)
    for _ in range(steps):
        opt.zero_grad()
        logit, forecast = model(x)
        loss = nn.functional.cross_entropy(
            logit, y
        ) + 0.7 * nn.functional.binary_cross_entropy_with_logits(forecast, z)
        loss.backward()
        opt.step()
    return dict(
        site=site, parent=fingerprint(base), count=len(x), weights=params(model)
    )


def aggregate(base, updates):
    if len(updates) < 2 or len({x["site"] for x in updates}) != len(updates):
        raise ValueError("Supply distinct sites")
    for u in updates:
        if (
            set(u) != {"site", "parent", "count", "weights"}
            or u["parent"] != fingerprint(base)
            or type(u["count"]) is not int
            or not 8 <= u["count"] <= 100000
        ):
            raise ValueError("Invalid or stale update")
        state(u["weights"])
    return {
        k: np.average(
            [u["weights"][k] for u in updates],
            axis=0,
            weights=[u["count"] for u in updates],
        )
        .astype("float32")
        .tolist()
        for k in base
    }


def motor(seed, n):
    rng = np.random.default_rng(seed)
    v = tensor(
        np.column_stack(
            [
                rng.uniform(1.15, 2.6, n),
                rng.uniform(0.7, 3.3, n),
                rng.uniform(105, 247, n),
                rng.uniform(0.48, 1.19, n),
            ]
        )
    )
    r, b, w, load = v.T
    i = (load + b) * 0.0001 * w / 0.032
    u = r * i + 0.032 * w
    raw = torch.stack([u, i, w, load], 1)
    return raw + tensor(rng.normal(0, [0.015, 0.009, 0.15, 0.002], raw.shape)), v[:, :2]


def physical():
    # Inverse steady-state PINN. Enforce Kirchhoff and shaft torque equations
    # at all 6000 collocation points. Only 150 also expose target parameters.
    model = nn.Sequential(
        nn.Linear(4, 24), nn.Tanh(), nn.Linear(24, 24), nn.Tanh(), nn.Linear(24, 2)
    )
    opt = torch.optim.Adam(model.parameters(), lr=0.01)
    x, y = motor(53, 6000)
    mean = x.mean(0)
    scale = x.std(0)
    u, i, w, load = x.T
    for _ in range(480):
        opt.zero_grad()
        out = model((x - mean) / scale)
        r, b = out.T
        electrical = u - 0.032 * w - r * i
        torque = (0.032 * i - (b + load) * 1e-4 * w) * 35
        loss = (
            electrical.square().mean()
            + torque.square().mean()
            + 0.2 * (out[:150] - y[:150]).square().mean()
        )
        loss.backward()
        opt.step()
    test, truth = motor(890, 1000)
    err = (model((test - mean) / scale) - truth).abs().mean(0).detach().numpy()
    return params(model) | dict(mean=mean.tolist(), scale=scale.tolist()), dict(
        test=1000, ohm_mae=float(err[0]), friction_mae=float(err[1] * 1e-4)
    )


def parity(model, x, dest):
    import onnxruntime as rt
    rt.disable_telemetry_events()

    torch.onnx.export(
        model.eval(),
        x[:2],
        dest,
        input_names=["features"],
        output_names=["root", "future"],
        dynamic_axes={
            "features": {0: "batch"},
            "root": {0: "batch"},
            "future": {0: "batch"},
        },
        dynamo=False,
        opset_version=17,
    )
    sess = rt.InferenceSession(str(dest), providers=["CPUExecutionProvider"])
    ref = sess.run(None, {"features": x.numpy()})
    delta = max(
        float(np.max(abs(a - b.detach().numpy()))) for a, b in zip(ref, model(x))
    )
    if delta > 1e-4:
        raise ValueError("ONNX parity failure")
    return delta


def train(out):
    torch.manual_seed(21)
    base = params(Graph())
    sites = [
        samples(111 + i, n, offset)
        for i, (n, offset) in enumerate([(384, 0), (480, 1), (432, 2)])
    ]
    for _ in range(14):
        base = aggregate(
            base, [local(base, "site" + str(i), data) for i, data in enumerate(sites)]
        )
    x, y, z = samples(5073, 480, 1)
    model = state(base)
    a, f = model(x)
    p = a.softmax(1).detach().numpy()
    probs = np.array([g.infer(row, base)[0] for row in x.numpy()])
    np.testing.assert_allclose(p, probs, atol=1e-5)
    metrics = dict(
        source="Synthetic plant histories and motor balances",
        sites=[len(x[0]) for x in sites],
        rounds=14,
        test=len(y),
        root_correct=int((a.argmax(1) == y).sum()),
        confusion=np.bincount((8 * y + a.argmax(1)).numpy(), minlength=64)
        .reshape(8, 8)
        .tolist(),
        future_brier=(f.sigmoid() - z).square().mean(0).detach().tolist(),
        event_rate=z.mean(0).tolist(),
    )
    out.mkdir(exist_ok=True, parents=True)
    metrics["onnx_max_logit_difference"] = parity(model, x, out / "graph.onnx")
    physics, metrics["motor"] = physical()
    policy = [int(r.split()[0]) for r in g.run("train").splitlines()]
    (out / "plant-model.json").write_text(
        json.dumps(
            dict(graph=base, physics=physics, policy=policy),
            allow_nan=False,
            separators=(",", ":"),
        )
        + "\n"
    )
    (out / "metrics.json").write_text(json.dumps(metrics, indent=2) + "\n")
    print(json.dumps(metrics))


def main():
    p = argparse.ArgumentParser()
    subs = p.add_subparsers(dest="cmd", required=True)
    for op in ("train", "local", "merge"):
        cmd = subs.add_parser(op)
        cmd.add_argument("--out", type=Path, required=True)
        if op != "train":
            cmd.add_argument("--base", type=Path, default=g.MODEL)
        if op == "local":
            cmd.add_argument("--site", required=True)
            cmd.add_argument("--data", type=Path, required=True)
        if op == "merge":
            cmd.add_argument("updates", nargs="+", type=Path)
    a = p.parse_args()
    if a.cmd == "train":
        return train(a.out)
    m = json.loads(a.base.read_text())
    if a.cmd == "local":
        with np.load(a.data, allow_pickle=False) as data:
            raw = data["windows"]
            truth = data["root"]
            if (
                raw.shape[1:] != (76, 10)
                or not np.issubdtype(truth.dtype, np.integer)
                or not np.isfinite(raw).all()
            ):
                raise ValueError("Invalid training set")
            records = (
                tensor([g.features(r) for r in raw]),
                torch.tensor(truth, dtype=torch.long),
                tensor([g.targets(r) for r in raw]),
            )
            result = local(m["graph"], a.site, records)
    else:
        result = m | dict(
            graph=aggregate(m["graph"], [json.loads(p.read_text()) for p in a.updates])
        )
    with a.out.open("x") as f:
        json.dump(result, f, allow_nan=False)


if __name__ == "__main__":
    main()
