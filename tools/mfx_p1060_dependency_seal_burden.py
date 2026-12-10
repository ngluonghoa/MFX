"""Source-specific dependency slot and archive seal burden; research only."""
from collections import Counter
from datetime import timedelta
from tools.mfx_p980_civil_day_deficit import DAY, HOUR, H4, day_occupancy


def dependency_slot_burden(deps, clocks, cutoff, step):
    """Count actual source slots within the fixed dependency set, no interpolation."""
    counts = Counter({k:0 for k in ("expected","visible","later_sealed","absent")})
    for day,state,seal in deps:
        slots = day_occupancy(clocks,day,cutoff,step)
        if (slots["absent"] == 0) != (seal is not None):
            raise ValueError("P1060_SLOT_DRIFT")
        if seal is not None and (seal <= cutoff) != (slots["visible"] == slots["expected"]):
            raise ValueError("P1060_SLOT_DRIFT")
        if (state == "COMPLETE_VISIBLE") != (slots["visible"] == slots["expected"]):
            raise ValueError("P1060_SLOT_DRIFT")
        counts.update(slots)
    if counts["expected"] != counts["visible"]+counts["later_sealed"]+counts["absent"]:
        raise ValueError("P1060_SLOT_DRIFT")
    return dict(counts)

def deficit_runs(deps):
    """Lengths of consecutive incomplete civil days in an ordered dependency set."""
    from itertools import groupby
    if any(b[0]-a[0] != DAY for a,b in zip(deps,deps[1:])):
        raise ValueError("P1061_DEPENDENCY_GRID")
    return tuple(sum(1 for _ in group) for missing,group in
                 groupby(deps,key=lambda row:row[2] is None) if missing)

def seal_cohorts(local, bridge):
    """Private map of exact archive seal to role counts, excluding incomplete days."""
    cohorts = {}
    for role,deps in (("local",local),("bridge",bridge)):
        for _,_,seal in deps:
            if seal is not None:
                cohorts.setdefault(seal,Counter())[role] += 1
    return cohorts

