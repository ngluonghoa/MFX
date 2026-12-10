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

