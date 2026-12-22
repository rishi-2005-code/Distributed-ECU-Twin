"""Second reader for a process incident. No fault mask, event seed or future input."""

import json
from functools import lru_cache

import numpy as np

from ..neuro import graph

FILE = graph.MODEL.with_name("reader.json")


def features(frame):
    x = np.asarray(frame, dtype=float)[:16]
    if x.shape != (16, 10) or not np.isfinite(x).all():
        raise ValueError("Require 16 complete samples")
    a, b = x[:8], x[8:]
    # Preserve simultaneous flow and power changes, especially the change at onset.
    d = np.diff(x, axis=0)
    stats = [
        a.mean(0),
        b.mean(0),
        b.mean(0) - a.mean(0),
        b.max(0),
        b.min(0),
        b.std(0),
        d[7],
        d[8:].min(0),
        d[8:].max(0),
    ]
    return np.concatenate(
        [
            *stats,
            [
                (~np.isin(b[:, 9], [0, 1, 3, 7, 15])).sum(),
                (b[:, 7] < 0.01).sum(),
                (b[:, 4:7] < 0.01).all(1).sum(),
            ],
        ]
    )


@lru_cache
def model():
    return json.loads(FILE.read_text())


def read(frame, tree=None):
    x = features(frame)
    tree = model() if tree is None else tree
    i = 0
    while len(tree[i]) == 4:
        j, t, left, right = tree[i]
        i = left if np.float32(x[j]) <= t else right
    return np.asarray(tree[i])


def compare(frame, primary):
    p = read(frame)
    best = p.argmax()
    return dict(
        hypothesis=graph.CAUSES[best],
        training_leaf_share=float(p[best]),
        review=bool(
            primary["ambiguous"]
            or p[best] < 0.8
            or primary["hypotheses"][0]["cause"] != graph.CAUSES[best]
        ),
        scope="Synthetic challenger only. Disagreement requires review.",
    )
