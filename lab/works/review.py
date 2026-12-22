"""Active review queue and site adaptation. Candidate predictions never replace a live model."""

import json

import numpy as np

from ..fleet.store import count, dump, note, sha
from ..neuro import graph
from . import flag, items, series
from .inference import compare

SCHEMA = """
CREATE TABLE IF NOT EXISTS incidents (
  id INTEGER PRIMARY KEY, asset TEXT, ref TEXT, digest TEXT UNIQUE,
  embedding TEXT, first TEXT, second TEXT, priority REAL,
  proposed TEXT, author TEXT, verdict TEXT, reviewer TEXT, reason TEXT
);
CREATE TABLE IF NOT EXISTS candidates (
  id INTEGER PRIMARY KEY, digest TEXT UNIQUE, report TEXT, author TEXT
);
"""


def vector(frame):
    # Adapt to process scale using the pre-onset state, then append frozen graph probabilities.
    a, b = frame[:8], frame[8:]
    centered = (b - a.mean(0)) / np.maximum(
        a.std(0), [0.4, 0.2, 0.1, 1, 1, 1, 1, 0.4, 0.05, 1]
    )
    return np.concatenate(
        [
            np.clip(centered.mean(0), -4, 4),
            np.clip(centered.std(0), 0, 4),
            graph.infer(graph.features(frame))[0] * 4,
        ]
    )


def fit(rows):
    """Cross-fit a class centroid on reviewed labels only, excluding whole assets."""
    x = np.array([json.loads(r["embedding"]) for r in rows])
    y = np.array([r["proposed"] for r in rows])
    labels = sorted(set(y))
    keys = np.array([r["asset"] for r in rows])
    if len(labels) < 2 or any(len(set(keys[y == k])) < 3 for k in labels):
        raise ValueError(
            "Need at least two causes with three independently reviewed assets each"
        )

    def centers(mask):
        return np.array(
            [
                np.mean(
                    [
                        x[(y == label) & (keys == k)].mean(0)
                        for k in sorted(set(keys[mask & (y == label)]))
                    ],
                    axis=0,
                )
                for label in labels
            ]
        )

    wins = 0
    for key in sorted(set(keys)):
        test = keys == key
        mu = centers(~test)
        preds = np.argmin(np.linalg.norm(x[test, None] - mu, axis=2), axis=1)
        wins += int(np.sum(np.array(labels)[preds] == y[test]))
    return dict(
        labels=labels,
        centers=centers(np.ones(len(keys), dtype=bool)).tolist(),
        assets=len(set(keys)),
        cases=len(y),
        correct=wins,
        baseline=sum(r["first"] == r["proposed"] for r in rows),
        scope="Leave one asset out, reviewed sample only. Shadow use only.",
    )


def queue(s):
    rows = s.many(
        "SELECT id,asset,ref,first,second,priority,proposed,author,verdict,reviewer FROM incidents ORDER BY verdict IS NOT NULL,priority DESC,id DESC LIMIT 100"
    )
    model = s.one(
        "SELECT id,digest,report FROM candidates ORDER BY id DESC LIMIT 1",
        required=False,
    )
    if model:
        stats = json.loads(model.pop("report"))
        mu = np.array(stats.pop("centers"))
        for row in rows:
            if not row["verdict"]:
                x = json.loads(
                    s.one("SELECT embedding FROM incidents WHERE id=?", (row["id"],))[
                        "embedding"
                    ]
                )
                row["shadow"] = stats["labels"][
                    int(np.argmin(np.linalg.norm(mu - x, axis=1)))
                ]
        model.update(stats)
    return dict(items=rows, model=model, labels=graph.CAUSES)


def handle(s, op, p, actor):
    if op == "incident":
        if p.get("origin") != "import":
            raise ValueError("Attach an imported incident with a source reference")
        key = s.asset(p["asset"])["id"]
        raw = np.array(
            [series(row, 10, -1e6, 1e6) for row in items(p["frame"], 16, 16)],
            dtype=float,
        )
        primary = graph.diagnose(raw)
        second = compare(raw, primary)
        top = primary["hypotheses"][0]
        score = round(1 - top["score"] + int(second["review"]), 5)
        digest = sha(raw.tolist())
        row = s.sql(
            "INSERT INTO incidents(asset,ref,digest,embedding,first,second,priority) VALUES(?,?,?,?,?,?,?)",
            (
                key,
                note(p["reference"]),
                digest,
                dump(vector(raw).tolist()),
                top["cause"],
                second["hypothesis"],
                score,
            ),
        )
        return dict(id=row.lastrowid, primary=primary, second=second, priority=score)
    if op == "learn":
        rows = s.many("SELECT * FROM incidents WHERE verdict='Accepted' ORDER BY id")
        if len(rows) > 2000:
            raise ValueError("Export a bounded training cohort")
        data = fit(rows)
        fingerprint = sha(rows)
        s.sql(
            "INSERT OR IGNORE INTO candidates(digest,report,author) VALUES(?,?,?)",
            (fingerprint, dump(data), actor),
        )
        return dict(digest=fingerprint, **data)
    idx = count(p["id"])
    row = s.one("SELECT * FROM incidents WHERE id=? AND verdict IS NULL", (idx,))
    if op == "label":
        if row["author"] or p["cause"] not in graph.CAUSES:
            raise ValueError("Check label or review state")
        s.sql(
            "UPDATE incidents SET proposed=?,author=? WHERE id=?",
            (p["cause"], actor, idx),
        )
        return dict(id=idx, status="Pending")
    if not row["author"] or actor == row["author"]:
        raise PermissionError("Require a separate reviewer after labeling")
    status = "Accepted" if flag(p["accept"]) else "Rejected"
    s.sql(
        "UPDATE incidents SET verdict=?,reviewer=?,reason=? WHERE id=?",
        (status, actor, note(p["reason"]), idx),
    )
    return dict(id=idx, status=status)
