"""Directed plant graph. Features contain measurements available by the cutoff."""

import json
import subprocess
from functools import lru_cache

import numpy as np

from ..data import ROOT

ENGINE = ROOT / "build/neuro"
NODES = ("Wet well", "Buffer", "Screen", "Outlet")
CAUSES = (
    "Normal flow",
    "Pumping loss",
    "Cutting loss",
    "Conveyor jam",
    "Inlet surge",
    "Level signal fault",
    "Shared power loss",
    "Quality loss",
)
MASKS = (0, 3, 12, 16, 32, 64, 256, 2048)
# Incoming and returning effects on a stage are represented separately.
UP = np.eye(4, k=-1)
DOWN = UP.T
MODEL = ROOT / "research" / "plant-model.json"


def run(cmd, text=""):
    if not ENGINE.is_file():
        raise ValueError("Build the studies with make all")
    return subprocess.check_output([ENGINE, cmd], input=text, text=True, timeout=30)


def batch(cases):
    if not cases:
        raise ValueError("Supply at least one scenario")
    raw = run("window", "".join(" ".join(map(str, row)) + "\n" for row in cases))
    return np.fromstring(raw, sep=" ").reshape(len(cases), 76, 10)


def features(rows):
    """Eight pre-event and eight observed one-minute samples. No future fields."""
    x = np.asarray(rows, dtype=float)
    if x.ndim != 2 or x.shape[1] != 10 or len(x) < 16 or not np.isfinite(x[:16]).all():
        raise ValueError("Need 16 complete telemetry frames")
    a = x[:8]
    b = x[8:16]
    mass = np.column_stack([x[:16, :3] / [20, 8, 4], x[:16, 8]])
    flow = x[:16, 3:7] / 17
    invalid = ~np.isin(b[:, 9], [0, 1, 3, 7, 15])
    common = [
        np.mean(b[:, 7]) / 11,
        np.mean(invalid),
        np.mean(b[:, 8]),
        np.mean(a[:, 7]) / 11,
    ]
    return np.column_stack(
        (
            np.eye(4),
            mass[7],
            mass[15],
            mass[15] - mass[7],
            flow[:8].mean(0),
            flow[8:].mean(0),
            flow[8:].max(0),
            np.tile(common, (4, 1)),
        )
    )


def targets(w):
    # Independent forecast targets for high storage and stopped downstream output.
    return [
        *np.any(w[16:, :3] >= [18, 7.44, 3.6], axis=0).astype(int).tolist(),
        int(np.mean(w[16:, 6] < 0.01) > 0.5),
    ]


def cypher():
    lines = ["MERGE (:Stage {name:'" + name + "'})" for name in NODES]
    for a, b in zip(NODES, NODES[1:]):
        lines.append(
            "MATCH (a:Stage {name:'"
            + a
            + "'}),(b:Stage {name:'"
            + b
            + "'}) MERGE (a)-[:FEEDS]->(b) MERGE (b)-[:CAN_BLOCK]->(a)"
        )
    return ";\n".join(lines) + ";\n"


@lru_cache(maxsize=1)
def weights():
    return json.loads(MODEL.read_text())


def infer(matrix, model=None):
    w = weights()["graph"] if model is None else model

    def layer(name, x):
        return x @ np.asarray(w[name + ".weight"]).T + w[name + ".bias"]

    h = matrix
    for key in ("g1", "g2"):
        h = np.maximum(0, layer(key, np.concatenate([h, UP @ h, DOWN @ h], axis=-1)))
    logits = layer("root", h.reshape(-1))
    e = np.exp(logits - logits.max())
    p = e / e.sum()
    future = 1 / (1 + np.exp(-np.clip(layer("forecast", h).ravel(), -40, 40)))
    return p, future


def diagnose(frame):
    p, f = infer(features(frame))
    order = p.argsort()[::-1]
    return dict(
        hypotheses=[
            dict(cause=CAUSES[i], score=round(float(p[i]), 5)) for i in order[:3]
        ],
        stage_scores=dict(zip(NODES, f.round(5).tolist())),
        ambiguous=bool(p[order[0]] < 0.6),
        minute_count=16,
    )
