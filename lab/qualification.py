"""Automated evidence for native firmware loops, recorded sensors and field labels."""

import csv
import subprocess

import numpy as np

from .data import ROOT, SCENARIOS, parse, reasons
from .health import CLASSES, predict
from .serialio import COMMANDS, verify
from .twin import observe, windows


def diagnostics(d):
    faults = d["faults"].astype(int)
    ts = d["ms"]
    seq = np.diff(d["seq"]) % 256
    periods = np.diff(ts)
    events = []
    for k in np.flatnonzero(faults & ~np.r_[0, faults[:-1]]):
        mask = int(faults[k])
        valid = bool(d["valid"][k])
        prior = np.flatnonzero(d["valid"][:k])
        last = int(prior[-1]) if len(prior) else None
        names = ["rpm", "temp_c", "bus_a", "bus_v", "load_ohm", "duty", "fan_rpm"]

        def sample(i, names=names):
            if i is None:
                return None
            return {key: float(d[key][i]) for key in ["ms", *names]}

        events.append(
            {
                "idx": int(k),
                "ms": int(ts[k]),
                "mask": mask,
                "reasons": reasons(mask),
                "now": sample(k) if valid else None,
                "previous": sample(last),
            }
        )
    return {
        "freeze_frames": events,
        "invalid": int((d["valid"] == 0).sum()),
        "duplicate": int((seq == 0).sum()),
        "jumps": int((seq > 1).sum()),
        "duration_s": round(float(np.ptp(ts) / 1000), 3),
        "max_interval_ms": float(periods.max()) if len(periods) else None,
        "p99_interval_ms": float(np.percentile(periods, 99)) if len(periods) else None,
    }


def campaign(out, trials=12):
    if not 1 <= trials <= 12:
        raise ValueError("Expected 1–12 trials")
    result = []
    for n in range(trials):
        seed = 42 + n * 345678901
        for name in SCENARIOS:
            raw = subprocess.check_output(
                [
                    str(ROOT / "build" / "firmware_loop"),
                    name,
                    chr(65 + n),
                    COMMANDS[name].decode(),
                ],
                text=True,
                timeout=15,
            )
            d = parse(raw)
            checks = verify(d, name, hardware=True)
            info = diagnostics(d)
            active = [e for e in info["freeze_frames"] if e["ms"] >= 1500]
            result.append(
                dict(
                    scenario=name,
                    seed=seed,
                    passed=all(checks.values()),
                    failed=" ".join(k for k, v in checks.items() if not v),
                    first_trip_ms=active[0]["ms"] if active else "",
                    max_interval_ms=info["max_interval_ms"],
                )
            )
    out.parent.mkdir(exist_ok=True, parents=True)
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=result[0].keys(), lineterminator="\n")
        w.writeheader()
        w.writerows(result)
    return {
        "mode": "mocked firmware I/O",
        "runs": len(result),
        "passed": sum(r["passed"] for r in result),
    }


def score_recordings(manifest):
    """One constant post-onset label per recording. Summarize operational events."""
    from hashlib import sha256

    from sklearn.metrics import confusion_matrix, f1_score

    items = []
    healthy_s = 0
    fp = 0
    y = []
    pred = []
    seen = set()
    with manifest.open() as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        path = manifest.parent / row["file"]
        raw = path.read_bytes()
        digest = sha256(raw).hexdigest()
        if digest in seen:
            raise ValueError("Duplicate recording")
        seen.add(digest)
        label = row["label"]
        if label not in CLASSES or not row["machine"] or not row["day"]:
            raise ValueError("Missing label or identity")
        d = parse(raw.decode("utf8"))
        t = (d["ms"] - d["ms"][0]) / 1000
        onset = float(row["onset_s"]) if label != "healthy" else float("inf")
        if label != "healthy" and not 0 <= onset < t[-1]:
            raise ValueError("Onset outside recording")
        ids, x = windows(d, observe(d))
        preds = predict(x)
        delay = None
        prev = None
        last = None
        active = False
        for k, estimate in zip(ids, preds):
            if last is None or k - last != 50:
                prev = None
                active = False
            last = k
            guess = estimate["label"]
            target = label if t[k] >= onset else "healthy"
            y.append(target)
            pred.append(guess)
            if target == "healthy":
                healthy_s += 0.5
            if guess == "healthy":
                active = False
            if guess != "healthy" and prev == guess:
                if not active and target == "healthy":
                    fp += 1
                if guess == target and delay is None and t[k - 50] >= onset:
                    delay = round(float(t[k] - onset), 3)
                active = True
            prev = guess
        items.append(
            {
                "machine": row["machine"],
                "day": row["day"],
                "sha256": digest,
                "windows": len(ids),
                "class": label,
                "delay_s": delay,
            }
        )
    if not y:
        raise ValueError("No eligible windows")
    return {
        "records": items,
        "labels": list(CLASSES),
        "confusion": confusion_matrix(y, pred, labels=CLASSES).tolist(),
        "macro_f1_observed_classes": float(
            f1_score(y, pred, average="macro", zero_division=0)
        ),
        "healthy_scored_hours": healthy_s / 3600,
        "false_episodes": fp,
        "false_episodes_per_hour": fp * 3600 / healthy_s if healthy_s else None,
    }
