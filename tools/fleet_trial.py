"""Measure a local synthetic workload. Does not open a socket or write a site database."""

import argparse
import json
import sys
from pathlib import Path
from time import perf_counter

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from lab.fleet.demo import demo
from lab.fleet.store import dump


def trial(size):
    start = perf_counter()
    s = demo(size)
    try:
        ready = perf_counter()
        data = s.call("fleet")
        done = perf_counter()
        samples = s.one("SELECT COUNT(*) AS n FROM samples")["n"]
        if samples != 12 * size or sum(data["counts"].values()) != size:
            raise RuntimeError("Incomplete fleet")
        return dict(
            source="Synthetic, single process, in-memory SQLite",
            machines=size,
            observations=samples,
            counts=data["counts"],
            work_orders=len(data["jobs"]),
            seed_s=round(ready - start, 4),
            summary_s=round(done - ready, 4),
            response_bytes=len(dump(data).encode()),
            scope="One cold summary. Excludes transport, browser rendering, disk, concurrent writers and long-term retention.",
        )
    finally:
        s.db.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--size", type=int, default=1000)
    print(json.dumps(trial(parser.parse_args().size), indent=2))
