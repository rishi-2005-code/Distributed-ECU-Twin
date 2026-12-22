"""Frozen comparison with an additional, independently seeded synthetic assessment."""

import argparse
import json

import numpy as np
from sklearn.tree import DecisionTreeClassifier

from lab.data import ROOT
from lab.neuro import graph as g
from lab.works import inference as m


def cases(seed, n, offset):
    rng = np.random.default_rng(seed)
    ids = rng.permutation(np.arange(n) % len(g.MASKS))
    rows = [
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
    return rows, ids


def run(train=False):
    rows, ids = cases(713829, 6400, 0.5)
    if train:
        t = (
            DecisionTreeClassifier(max_depth=13, min_samples_leaf=6, random_state=52)
            .fit([m.features(x) for x in g.batch(rows)], ids)
            .tree_
        )
        tree = [
            [
                int(t.feature[i]),
                float(t.threshold[i]),
                int(t.children_left[i]),
                int(t.children_right[i]),
            ]
            if t.children_left[i] != -1
            else (t.value[i, 0] / t.value[i, 0].sum()).round(8).tolist()
            for i in range(t.node_count)
        ]
        m.FILE.write_text(json.dumps(tree, separators=(",", ":")) + "\n")
        m.model.cache_clear()
    results = []
    seen = set(rows)
    for seed, n, offset in [(5073, 480, 1), (650971, 1600, 1.5)]:
        test, y = cases(seed, n, offset)
        if seen.intersection(test):
            raise RuntimeError("Duplicate test case")
        seen.update(test)
        x = g.batch(test)
        base = np.array([g.infer(g.features(a))[0] for a in x])
        other = np.array([m.read(a) for a in x])
        a, b = base.argmax(1), other.argmax(1)
        keep = (a == b) & (base.max(1) >= 0.6) & (other.max(1) >= 0.8)
        results.append(
            dict(
                seed=seed,
                size=n,
                offset=offset,
                original=int(sum(a == y)),
                challenger=int(sum(b == y)),
                agreed_confident=int(sum(keep)),
                correct_when_retained=int(sum(keep & (b == y))),
                review=int(sum(~keep)),
                confusion=np.bincount(8 * y + b, minlength=64).reshape(8, 8).tolist(),
            )
        )
    report = dict(
        scope="Simulated single injected causes. Supplied onset. Not a site performance estimate.",
        training=len(rows),
        order=g.CAUSES,
        assessments=results,
    )
    if train:
        (ROOT / "reports/works-reader.json").write_text(
            json.dumps(report, indent=2) + "\n"
        )
    elif (
        report["assessments"]
        != json.loads((ROOT / "reports/works-reader.json").read_text())["assessments"]
    ):
        raise RuntimeError("Study changed. Inspect the frozen comparison.")
    return report


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--train", action="store_true")
    print(json.dumps(run(p.parse_args().train), indent=2))
