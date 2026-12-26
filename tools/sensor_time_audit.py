"""Inspect one sensor stream's timestamps in seconds; never modifies data."""
import math


def audit(timestamps, max_gap):
    if not math.isfinite(max_gap) or max_gap <= 0:
        raise ValueError("positive finite max_gap required")
    times = list(timestamps)
    if not times or any(not math.isfinite(t) for t in times):
        raise ValueError("finite nonempty timestamps required")
    d = [b-a for a,b in zip(times,times[1:])]
    return {"samples":len(times),"duplicates":sum(x==0 for x in d),
            "backward":sum(x<0 for x in d),"large_gaps":sum(x>max_gap for x in d),
            "max_forward_gap":max([0]+d)}

if __name__ == "__main__":
    assert audit([0,1,1,0,5],2)=={"samples":5,"duplicates":1,"backward":1,"large_gaps":1,"max_forward_gap":5}
    print("Synthetic timestamp check passed")
