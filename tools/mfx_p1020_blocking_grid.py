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


def obstruction_runs(states):
    """Contiguous absent and late runs, without exposing clock coordinates."""
    if not states or any(x not in ("ABSENT","LATE","VISIBLE") for x in states):
        raise ValueError("P1021_STATES")
    from itertools import groupby
    runs = [(k,sum(1 for _ in v)) for k,v in groupby(states)]
    return {kind: tuple(n for k,n in runs if k == kind)
            for kind in ("ABSENT","LATE")}


def aligned_grid(m5_clocks, h4_clocks, day, cutoff):
    """An H4 bar is not four verified M5 hours; count aligned support only."""
    a = slot_partition(m5_clocks, day, cutoff, HOUR)
    b = slot_partition(h4_clocks, day, cutoff, H4)
    return tuple((state,a[4*i:4*i+4].count("VISIBLE"),
                  a[4*i:4*i+4].count("LATE"),a[4*i:4*i+4].count("ABSENT"))
                 for i,state in enumerate(b))


def remaining_seal(clocks, day, cutoff, step):
    """Exact eventual seal lag if all slots exist; never impute missing hours."""
    states = slot_partition(clocks,day,cutoff,step)
    if "ABSENT" in states:
        return None
    from datetime import timedelta
    seal = max(clocks[day+i*step] for i in range(DAY//step))
    return max(0,(seal-cutoff)//timedelta(microseconds=1))


def blocking_days(witness, rows, clocks, width, *, cutoff, step):
    """Private (role,day,state) records; no alternative suffix or pivot rule."""
    from tools.mfx_p1010_source_witness_obstruction import unmatched_profile
    from tools.mfx_p980_civil_day_deficit import source_boundary, previous_day
    profile = unmatched_profile(witness,rows,clocks,width,cutoff=cutoff,step=step)
    window = witness[1]
    result = [("LEFT" if i<width else "CENTER" if i==width else "RIGHT",
               row.day,state) for i,(row,state) in enumerate(zip(window,profile[5]))
              if state != "COMPLETE_VISIBLE"]
    if profile[4] != "NOT_BLOCKED":
        length,reason = source_boundary(clocks,rows,cutoff,step)
        result.append(("NEWER_SUFFIX",previous_day(cutoff)-length*DAY,reason))
    return tuple(result)


def blocker_grid_profile(m5_clocks,h4_clocks,day,cutoff,step):
    """Bounded numeric geometry only; no raw timestamps or prices."""
    from collections import Counter
    clocks=m5_clocks if step==HOUR else h4_clocks
    states=slot_partition(clocks,day,cutoff,step)
    runs=obstruction_runs(states)
    aligned=Counter(f"{h4}|{v}|{l}|{a}" for h4,v,l,a in
                    aligned_grid(m5_clocks,h4_clocks,day,cutoff))
    return {"visible":states.count("VISIBLE"),"late":states.count("LATE"),
            "absent":states.count("ABSENT"),
            "absent_runs":list(runs["ABSENT"]),"late_runs":list(runs["LATE"]),
            "aligned_counts":dict(sorted(aligned.items())),
            "remaining_seal_microseconds":remaining_seal(clocks,day,cutoff,step)}


def blocker_events(first,second,m5_clocks,h4_clocks,width,cutoff,step):
    """Private original unmatched witness inventory and causal blocker identities."""
    from tools.mfx_p1000_pivot_witness_census import candidate_windows
    clocks=m5_clocks if step==HOUR else h4_clocks
    a,b=(candidate_windows(rows,width,cutoff=cutoff) for rows in (first,second))
    return {(day,witness[0]):blocking_days(witness,second,clocks,width,
                                           cutoff=cutoff,step=step)
            for day,witness in a.items() if witness[0] in ("HIGH","LOW")
            and (day not in b or b[day][0]!=witness[0])}


def blocker_transition(clocks,day,original,decision,step):
    """Later seals may become visible but cannot rewrite the original grid."""
    if decision<original:
        raise ValueError("P1027_CLOCK_ORDER")
    a,b=(slot_partition(clocks,day,t,step) for t in (original,decision))
    if any(x!=y and (x,y)!=("LATE","VISIBLE") for x,y in zip(a,b)):
        raise ValueError("P1027_SLOT_DRIFT")
    gained=sum(x=="LATE" and y=="VISIBLE" for x,y in zip(a,b))
    return ("PARTIAL_REMAINS" if "ABSENT" in b else
            "STILL_UNSEALED" if "LATE" in b else "ALL_VISIBLE"),gained
