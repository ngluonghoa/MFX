"""Private observed partial-grid price evidence, never reconstructed OHLC or trading authority."""
from tools.mfx_p980_civil_day_deficit import HOUR, H4, DAY


def m5_hour_prices(raw, commits):
    from tools.mfx_p910_full_m5_readiness import _validate_raw
    from tools.mfx_p970_civil_day_evidence import _ohlc
    from tools.mfx_p980_civil_day_deficit import m5_slot_clocks
    clocks=m5_slot_clocks(raw,commits)
    _validate_raw(raw,commits)
    result={}
    for i,(known,end) in enumerate(commits):
        start=end-HOUR
        if start not in clocks:
            continue
        bars=tuple(_ohlc(b) for b in raw[12*i:12*(i+1)])
        result[start]=(known,(bars[0][0],max(b[1] for b in bars),
                              min(b[2] for b in bars),bars[-1][3]))
    if {k:v[0] for k,v in result.items()}!=clocks:
        raise ValueError("P1030_M5_CLOCK_DRIFT")
    return result


def h4_bar_prices(history):
    from tools.mfx_p920_full_h4_readiness import native_visibility
    from tools.mfx_h4_source_coverage import _native_label
    from tools.mfx_p970_civil_day_evidence import _ohlc
    from tools.mfx_p980_civil_day_deficit import h4_slot_clocks
    native=native_visibility(history)
    clocks=h4_slot_clocks(history)
    result={}
    for _,bars in history:
        for bar in bars:
            stamp=_native_label(bar.native_open_label)
            if stamp in clocks:
                result[stamp]=(native[stamp],_ohlc(bar))
    if {k:v[0] for k,v in result.items()}!=clocks:
        raise ValueError("P1031_H4_CLOCK_DRIFT")
    return result


def observed_envelope(index,start,cutoff,step,count):
    """Private observed extrema, and endpoints only when their exact slots exist."""
    from mfx_research.p277_civil_day_research import _utc
    _utc(start)
    _utc(cutoff)
    if step not in (HOUR,H4) or count not in (4,6,24) or start+count*step>cutoff:
        raise ValueError("P1032_CLOSED_GRID")
    grid=tuple(start+i*step for i in range(count))
    visible={k:index[k][1] for k in grid if k in index and index[k][0]<=cutoff}
    if not visible:
        return {"count":0,"high":None,"low":None,"open":None,"close":None}
    return {"count":len(visible),"high":max(v[1] for v in visible.values()),
            "low":min(v[2] for v in visible.values()),
            "open":visible[grid[0]][0] if grid[0] in visible else None,
            "close":visible[grid[-1]][3] if grid[-1] in visible else None}


def envelope_relation(observed,native,expected):
    """A contained partial envelope is not exact OHLC parity."""
    if not observed["count"]:
        return "NO_OBSERVED_SLOTS"
    if native is None:
        return "NATIVE_NOT_VISIBLE"
    if observed["high"]>native[1] or observed["low"]<native[2]:
        return "OBSERVED_EXTREMA_OUTSIDE"
    if ((observed["open"] is not None and observed["open"]!=native[0]) or
            (observed["close"] is not None and observed["close"]!=native[3])):
        return "OBSERVED_ENDPOINT_MISMATCH"
    if observed["count"]==expected:
        return ("COMPLETE_EXACT" if (observed["open"],observed["high"],
                 observed["low"],observed["close"])==native else "COMPLETE_DIFFERENT")
    return "PARTIAL_CONTAINED"


def aligned_price_relations(m5,h4,day,cutoff):
    from collections import Counter
    counts=Counter()
    for i in range(6):
        start=day+i*H4
        obs=observed_envelope(m5,start,cutoff,HOUR,4)
        native=h4.get(start)
        ref=native[1] if native is not None and native[0]<=cutoff else None
        counts[envelope_relation(obs,ref,4)]+=1
    return dict(sorted(counts.items()))


def day_price_relation(m5,h4,day,cutoff):
    """Do not infer the day's open, close or extremes from missing intervals."""
    obs=observed_envelope(m5,day,cutoff,HOUR,24)
    ref=observed_envelope(h4,day,cutoff,H4,6)
    native=(ref["open"],ref["high"],ref["low"],ref["close"]) if ref["count"]==6 else None
    return envelope_relation(obs,native,24)


def partial_neighbor_constraint(center,neighbor,reason):
    """Partial observations can refute but never establish a strict pivot."""
    if reason not in ("HIGH","LOW"):
        raise ValueError("P1036_REASON")
    if center is None:
        return "CENTER_UNAVAILABLE"
    if not neighbor["count"]:
        return "NO_NEIGHBOR_OBSERVATION"
    if reason=="HIGH" and neighbor["high"]>=center[1]:
        return "REFUTED_BY_OBSERVATION"
    if reason=="LOW" and neighbor["low"]<=center[2]:
        return "REFUTED_BY_OBSERVATION"
    return "NOT_REFUTED_NOT_CONFIRMED"


def blocker_price_profile(m5,h4,day,cutoff,step,role,reason,center):
    """Return only finite categorical evidence, never prices or private dates."""
    from tools.mfx_p1020_blocking_grid import slot_partition
    index=m5 if step==HOUR else h4
    clocks={k:v[0] for k,v in index.items()}
    states=slot_partition(clocks,day,cutoff,step)
    obs=observed_envelope(index,day,cutoff,step,DAY//step)
    if obs["count"]!=states.count("VISIBLE"):
        raise ValueError("P1037_GRID_DRIFT")
    relation=day_price_relation(m5,h4,day,cutoff)
    aligned=aligned_price_relations(m5,h4,day,cutoff)
    constraint=(partial_neighbor_constraint(center,obs,reason)
                if role in ("LEFT","RIGHT") else "NOT_NEIGHBOR")
    return {"day_relation":relation,"aligned_relations":aligned,
            "constraint":constraint,"visible_slots":obs["count"],
            "absent_slots":states.count("ABSENT"),"late_slots":states.count("LATE")}


def blocker_price_census(first,second,m5,h4,width,pairs,*,step):
    from collections import Counter
    import json
    from tools.mfx_p1020_blocking_grid import blocker_events
    from tools.mfx_p970_civil_day_evidence import day_index
    mc,hc=({k:v[0] for k,v in index.items()} for index in (m5,h4))
    indexed=day_index(second)
    keys,days,profiles=set(),set(),set()
    states,transitions=Counter(),Counter()
    witnesses=blockers=0
    for original,decision in pairs:
        if decision<original:
            raise ValueError("P1038_CLOCK_ORDER")
        events=blocker_events(first,second,mc,hc,width,original,step)
        witnesses+=len(events)
        for (center_day,reason),items in events.items():
            keys.add((center_day,reason))
            row=indexed.get(center_day)
            for role,day,state in items:
                blockers+=1
                days.add(day)
                result=[]
                for cutoff in (original,decision):
                    center=row.prices if row is not None and row.known<=cutoff else None
                    result.append(blocker_price_profile(m5,h4,day,cutoff,step,role,reason,center))
                label=role+"|"+state+"|"+reason
                a,b=(json.dumps(x,sort_keys=True,separators=(",",":")) for x in result)
                states[label]+=1
                key=label+"|"+a+">"+b
                profiles.add((day,key))
                transitions[key]+=1
    if sum(states.values())!=blockers or sum(transitions.values())!=blockers:
        raise ValueError("P1038_DENOMINATOR")
    return {"setups":len(pairs),"witness_exposures":witnesses,
            "unique_witnesses":len(keys),"unique_blocker_days":len(days),
            "blocker_exposures":blockers,"blocker_states":dict(sorted(states.items())),
            "exposure_price_transitions":dict(sorted(transitions.items())),
            "unique_day_price_transitions":dict(sorted(Counter(v for _,v in profiles).items()))}


def partial_price_evidence(raw,commits,native,m5,h4,*,prior):
    """Independent observed price evidence on exact P1029 original blockers."""
    from tools.mfx_p940_full_d1_joint import M15
    from mfx_research.p232_delayed_middle_pairs import (
        MAX_FULL_HOURS,middle_pair_clock_census,decision_clock_coverage,
    )
    mp,hp=m5_hour_prices(raw,commits),h4_bar_prices(native)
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
                value=blocker_price_census(first,second,mp,hp,width,clocks,step=step)
                old=prior["widths"][str(width)][label][name]
                for key in ("setups","witness_exposures","unique_witnesses",
                            "unique_blocker_days","blocker_exposures"):
                    if value[key]!=old[key]:
                        raise ValueError("P1039_BLOCKER_DRIFT")
                from collections import Counter
                states=Counter()
                for label_key,count in value["blocker_states"].items():
                    states[label_key.rsplit("|",1)[0]]+=count
                if dict(states)!=old["blocker_states"]:
                    raise ValueError("P1039_STATE_DRIFT")
                cohorts[name]=value
            out[label]=cohorts
        result[str(width)]=out
    return {"widths":result,"missing_prices_reconstructed":False,
            "partial_pivot_confirmed":False,"source_admission":False,
            "original_setup_reclassified":False,"numeric_policy_approved":False,
            "native_d1_calendar_qualified":False,"publisher_first_known_verified":False,
            "action":"NO_SIGNAL"}
