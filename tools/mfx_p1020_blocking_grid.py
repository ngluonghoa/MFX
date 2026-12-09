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
    aligned=Counter(f"{h4}|{visible}|{late}|{absent}" for h4,visible,late,absent in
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


def blocker_census(first,second,m5_clocks,h4_clocks,width,pairs,*,step):
    """Count independently by unique witness, blocker day and repeated event."""
    from collections import Counter
    import json
    clocks=m5_clocks if step==HOUR else h4_clocks
    keys,days,roles,profiles,transitions=set(),set(),set(),set(),set()
    counts,states,grid_counts,transition_counts=Counter(),Counter(),Counter(),Counter()
    exposures=0
    for original,decision in pairs:
        if decision<original:
            raise ValueError("P1027_CLOCK_ORDER")
        events=blocker_events(first,second,m5_clocks,h4_clocks,width,original,step)
        exposures+=len(events)
        for key,blockers in events.items():
            keys.add(key)
            counts["blocked" if blockers else "no_grid_blocker"]+=1
            for role,day,state in blockers:
                days.add(day)
                roles.add((key,role,day))
                label=role+"|"+state
                states[label]+=1
                grid=blocker_grid_profile(m5_clocks,h4_clocks,day,original,step)
                # Delay is an aggregate summary, not a clock or a unique-day ID.
                lag=grid.pop("remaining_seal_microseconds")
                grid["seal_status"]="INCOMPLETE" if lag is None else "LATE" if lag else "VISIBLE"
                grid_key=label+"|"+json.dumps(grid,sort_keys=True,separators=(",",":"))
                profiles.add((day,grid_key))
                grid_counts[grid_key]+=1
                status,gained=blocker_transition(clocks,day,original,decision,step)
                transition_key=label+"|"+status+"|"+str(gained)
                transitions.add((day,transition_key))
                transition_counts[transition_key]+=1
    if sum(counts.values())!=exposures or sum(states.values())!=sum(grid_counts.values()) or (
            sum(states.values())!=sum(transition_counts.values())):
        raise ValueError("P1028_DENOMINATOR")
    return {"setups":len(pairs),"witness_exposures":exposures,
            "unique_witnesses":len(keys),"unique_blocker_days":len(days),
            "unique_witness_role_days":len(roles),"blocker_exposures":sum(states.values()),
            "witness_states":dict(sorted(counts.items())),
            "blocker_states":dict(sorted(states.items())),
            "unique_day_profiles":dict(sorted(Counter(v for _,v in profiles).items())),
            "exposure_profiles":dict(sorted(grid_counts.items())),
            "unique_day_transitions":dict(sorted(Counter(v for _,v in transitions).items())),
            "exposure_transitions":dict(sorted(transition_counts.items()))}


def blocking_grid_evidence(raw,commits,native,m5,h4,*,prior):
    """Reconcile to P1019 exact source-only cohorts, without reconstructing gaps."""
    from tools.mfx_p980_civil_day_deficit import m5_slot_clocks,h4_slot_clocks
    from tools.mfx_p940_full_d1_joint import M15
    from mfx_research.p232_delayed_middle_pairs import (
        MAX_FULL_HOURS,middle_pair_clock_census,decision_clock_coverage,
    )
    mc,hc=m5_slot_clocks(raw,commits),h4_slot_clocks(native)
    census=middle_pair_clock_census(commits,max_hours=MAX_FULL_HOURS)
    decisions=decision_clock_coverage(commits,max_hours=MAX_FULL_HOURS)
    eligible={i for i in census.private_eligible_indices if decisions[i].complete}
    pairs=tuple((end-3*M15,known) for known,end in commits)
    result={}
    for width in (1,2):
        out={}
        for label,first,second,step in (("m5_only",m5,h4,H4),("h4_only",h4,m5,HOUR)):
            cohorts={}
            for name,clocks in (("full",pairs),("m5_joint",tuple(
                    p for i,p in enumerate(pairs) if i in eligible))):
                value=blocker_census(first,second,mc,hc,width,clocks,step=step)
                old=prior["widths"][str(width)][label][name]
                if (value["setups"]!=old["transition"]["setups"] or
                    value["witness_exposures"]!=old["original"]["exposures"] or
                    value["unique_witnesses"]!=old["original"]["unique_witnesses"]):
                    raise ValueError("P1029_SOURCE_DRIFT")
                cohorts[name]=value
            out[label]=cohorts
        result[str(width)]=out
    return {"widths":result,"missing_slots_backfilled":False,
            "source_admission":False,"original_setup_reclassified":False,
            "numeric_policy_approved":False,"native_d1_calendar_qualified":False,
            "publisher_first_known_verified":False,"action":"NO_SIGNAL"}
