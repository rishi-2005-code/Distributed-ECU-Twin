# Replica Log

A fault-injection lab for equipment telemetry. A gateway has an immutable reading for pump 7, sequence 42. Can it write while a storage node is offline, survive a retry, and restore the missing copy when that node returns?

Run these commands from this directory with Python 3.10+ and the standard library. The demo uses separate processes, HTTP on loopback and independent temporary SQLite files. It does not connect to the NeuroTwin fleet service or physical devices.

```sh
python3 demo.py
python3 -m unittest -v
```

## Expected experiment

| Action | What the client observes |
| --- | --- |
| Stop B and write 720 µm/s | C and A acknowledge, B appears offline |
| Restart B using its original database and read | B has no row, so the client repairs it |
| Read again | Three copies agree and no repair is necessary |
| Stop A and C | A single response raises Unavailable |

The demo deletes its temporary files when it finishes. To experiment manually, start these in three separate terminals. Keep each node ID paired with its own database.

```sh
python3 node.py a.sqlite --port 8101
python3 node.py b.sqlite --port 8102
python3 node.py c.sqlite --port 8103
```

In a fourth terminal:

```sh
python3 - <<'PY'
from cluster import Cluster
db = Cluster({"a": 8101, "b": 8102, "c": 8103})
print(db.owners("pump-7", 42))
print(db.write("pump-7", 42, 720))
print(db.read("pump-7", 42))
PY
```

## Protocol and assumptions

1. [The client](cluster.py) ranks stable node IDs by rendezvous hash of the sample key and node ID. Only the top three receive requests, in parallel. Ports are transport addresses and may change on restart. Placement costs O(N log N) with the current full sort.
2. [Each node](node.py) stores a sample under a composite primary key (device, sequence). PUT /samples/pump-7/42 accepts `{"vibration_um_s":720}`. A new row returns 201, an identical retry 200 and a conflicting value 409. GET returns 200 or 404. Success follows commit.
3. A write requires two acknowledgements. A read requires two valid responses, including explicit misses. Both contact all three owners and wait for completion or timeout to detect conflicts. With fixed membership, any two majorities intersect. An acknowledged immutable write is therefore visible to a subsequent quorum read if storage survives.
4. A read copies an observed value to responsive missing owners. Conflicting values raise Conflict. A repair failure is reported, and a later read can retry. Two misses and one timeout can only rule out a previously acknowledged write under the stated assumptions.

**Limits.** Use a single logical writer per immutable key. A write that fails to reach quorum may leave a visible copy. Retrying the same value is safe, and repair can propagate that partial write. This protocol has no transaction rollback across nodes, leader election, automatic rebalancing or consensus. Changing membership requires data migration. A loopback demo cannot establish multi-host availability. The HTTP endpoints are unauthenticated and intended only for isolated synthetic experiments.

## Verification

[Ten tests](test_replication.py) cover process restarts, durable reads, missing versus unavailable, conflicting writes, failed repair, malformed payloads and owner placement. One sends 24 concurrent retries of the same reading and checks each database contains exactly one row. Another verifies placement on 2,000 keys when adding a fifth node. All results can be reproduced without cloud credentials.
