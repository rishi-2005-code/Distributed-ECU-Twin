# Pilot sensor clock integrity

Before any real motor or pump trial, record source clock, gateway clock, timestamp units and whether each clock is monotonic or wall time. Use a shared reference event to estimate offset and drift across current, speed, pressure and vibration streams.

Inject a missing sample, duplicate timestamp and clock reset into a synthetic copy. Confirm the importer rejects or marks these events and that the twin does not treat a stale value as a new measurement. Calculate gaps from actual timestamps rather than nominal sampling rate.

Retain original data, synchronization method, and uncertainty separately from aligned data. If timing uncertainty is material relative to the fault transient, exclude the segment from latency claims. This protocol has not been performed on customer hardware.
