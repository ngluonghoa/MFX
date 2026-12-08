"""Private causal blocker grid evidence; no backfill, source selection or trade authority."""
from tools.mfx_p980_civil_day_deficit import HOUR, H4, DAY, day_occupancy


def slot_partition(clocks, day, cutoff, step):
    """Private ordered slot states, bound to the validated closed day."""
    counts = day_occupancy(clocks, day, cutoff, step)
    states = tuple("ABSENT" if stamp not in clocks else
                   "VISIBLE" if clocks[stamp] <= cutoff else "LATE"
                   for stamp in (day+i*step for i in range(DAY//step)))
    if (states.count("ABSENT"), states.count("VISIBLE"), states.count("LATE")) != (
            counts["absent"], counts["visible"], counts["later_sealed"]):
        raise ValueError("P1020_GRID_DRIFT")
    return states
