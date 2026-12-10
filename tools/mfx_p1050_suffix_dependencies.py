"""Causal fixed-horizon suffix dependency evidence; no pivot/source admission."""
from collections import Counter
from tools.mfx_p980_civil_day_deficit import DAY, HOUR, H4, day_state, day_occupancy, previous_day
from tools.mfx_p970_civil_day_evidence import day_index


def bridge_days(window, cutoff):
    """Only closed days strictly newer than the original exact witness."""
    if len(window) not in (3, 5):
        raise ValueError("P1050_WINDOW")
    day_index(window)
    last = previous_day(cutoff)
    if window[-1].day > last or any(b.day-a.day != DAY for a,b in zip(window,window[1:])):
        raise ValueError("P1050_WINDOW")
    start = window[-1].day+DAY
    return tuple(start+i*DAY for i in range((last-start)//DAY+1))

def dependency_days(days, rows, clocks, cutoff, step):
    """Private day states and exact seal iff every slot exists in the archive."""
    indexed = day_index(rows)
    result = []
    for day in days:
        counts = day_occupancy(clocks,day,cutoff,step)
        state = day_state(clocks,day,cutoff,step)
        row = indexed.get(day)
        seal = None
        if counts["absent"] == 0:
            seal = max(clocks[day+i*step] for i in range(DAY//step))
            if row is None or row.known != seal:
                raise ValueError("P1051_SEAL_DRIFT")
        elif row is not None:
            raise ValueError("P1051_SEAL_DRIFT")
        result.append((day,state,seal))
    return tuple(result)

def dependency_summary(deps):
    """Aggregate dependency burden without emitting timestamps or fabricated seals."""
    counts = Counter(state for _,state,_ in deps)
    missing = sum(seal is None for _,_,seal in deps)
    late = counts["FULL_GRID_NOT_YET_SEALED"]
    state = ("EMPTY" if not deps else "INCOMPLETE_ARCHIVE" if missing else
             "UNSEALED" if late else "COMPLETE_VISIBLE")
    return {"days":len(deps),"states":dict(sorted(counts.items())),
            "missing_days":missing,"late_days":late,"status":state}

def fixed_horizon_dependencies(window, rows, clocks, cutoff, step):
    """A missing newer day must not be mistaken for an incomplete local pivot."""
    bridge = bridge_days(window,cutoff)
    local = tuple(r.day for r in window)
    return (dependency_days(local,rows,clocks,cutoff,step),
            dependency_days(bridge,rows,clocks,cutoff,step))

def critical_seal(local, bridge):
    """Private earliest all-dependency seal for this fixed set, not a session SLA."""
    if not local:
        raise ValueError("P1054_LOCAL_REQUIRED")
    if any(seal is None for _,_,seal in local+bridge):
        return None,"INCOMPLETE_ARCHIVE"
    first = max(seal for _,_,seal in local)
    second = max((seal for _,_,seal in bridge),default=None)
    if second is None or first > second:
        return first,"LOCAL"
    if first == second:
        return first,"TIED"
    return second,"NEWER_BRIDGE"

def horizon_transition(window, rows, clocks, original, decision, step):
    """The moving decision horizon may gain new closed-day dependencies."""
    if decision < original:
        raise ValueError("P1055_CLOCK_ORDER")
    local, bridge = fixed_horizon_dependencies(window,rows,clocks,original,step)
    later_local, later_bridge = fixed_horizon_dependencies(window,rows,clocks,decision,step)
    fixed = later_bridge[:len(bridge)]
    added = later_bridge[len(bridge):]
    for old,new in zip(local+bridge,later_local+fixed):
        if old[::2] != new[::2] or (old[1] != new[1] and
                (old[1],new[1]) != ("FULL_GRID_NOT_YET_SEALED","COMPLETE_VISIBLE")):
            raise ValueError("P1055_DEPENDENCY_DRIFT")
    seal,role = critical_seal(local,bridge)
    return {"original_local":dependency_summary(local),"original_bridge":dependency_summary(bridge),
            "decision_local":dependency_summary(later_local),"decision_fixed_bridge":dependency_summary(fixed),
            "decision_added_bridge":dependency_summary(added),
            "fixed_critical_role":role,
            "fixed_seal_state":("INCOMPLETE_ARCHIVE" if seal is None else
                                "ORIGINAL_VISIBLE" if seal <= original else
                                "DECISION_VISIBLE" if seal <= decision else "STILL_LATE")}

def _visible(summary):
    return summary["status"] in ("EMPTY","COMPLETE_VISIBLE")


def causal_horizon_profile(index, rows, window, width, original, decision, step):
    """Cross-check existing exact causal geometry; no counterfactual qualification."""
    from tools.mfx_p1040_partial_window_constraints import constraint_transition
    clocks = {k:v[0] for k,v in index.items()}
    horizon = horizon_transition(window,rows,clocks,original,decision,step)
    a,b = constraint_transition(index,rows,window,width,original,decision,step)
    before = (_visible(horizon["original_local"]) and _visible(horizon["original_bridge"]))
    after = (_visible(horizon["decision_local"]) and _visible(horizon["decision_fixed_bridge"])
             and _visible(horizon["decision_added_bridge"]))
    if (before != a["suffix_visible"] or after != b["suffix_visible"] or
            a["complete_days"] != horizon["original_local"]["states"].get("COMPLETE_VISIBLE",0) or
            b["complete_days"] != horizon["decision_local"]["states"].get("COMPLETE_VISIBLE",0)):
        raise ValueError("P1056_VISIBILITY_DRIFT")
    return horizon,a,b

def decision_obstruction(reason, horizon, decision_profile):
    """Differentiate absence of custody from visible but different geometry."""
    if reason not in ("HIGH","LOW"):
        raise ValueError("P1057_REASON")
    fixed = horizon["fixed_seal_state"]
    if fixed == "INCOMPLETE_ARCHIVE":
        return "FIXED_ARCHIVE_INCOMPLETE"
    if fixed == "STILL_LATE":
        return "FIXED_STILL_LATE"
    if fixed not in ("ORIGINAL_VISIBLE","DECISION_VISIBLE"):
        raise ValueError("P1057_FIXED_STATE")
    if not _visible(horizon["decision_added_bridge"]):
        return "NEWLY_CLOSED_DEPENDENCY_BLOCKED"
    if not decision_profile["suffix_visible"]:
        raise ValueError("P1057_VISIBILITY_DRIFT")
    return ("COUNTERPART_DIRECTION_VISIBLE" if decision_profile["local_reason"] == reason
            else "VISIBLE_DIFFERENT_GEOMETRY")

def horizon_census(first,second,m5,h4,width,pairs,*,step):
    """Redacted exposure and unique-witness attribution; keep P1049 identity intact."""
    import json
    from tools.mfx_p1000_pivot_witness_census import candidate_windows
    from tools.mfx_p1020_blocking_grid import blocker_events
    index = m5 if step == HOUR else h4
    mc,hc = ({k:v[0] for k,v in x.items()} for x in (m5,h4))
    keys,profiles,obstructions,prior_profiles,days = set(),set(),set(),set(),set()
    counts,causes,prior_counts = Counter(),Counter(),Counter()
    blockers = 0
    for original,decision in pairs:
        if decision < original:
            raise ValueError("P1055_CLOCK_ORDER")
        events = blocker_events(first,second,mc,hc,width,original,step)
        windows = candidate_windows(first,width,cutoff=original)
        for key,items in events.items():
            day,reason = key
            keys.add(key)
            blockers += len(items)
            days.update(d for _,d,_ in items)
            horizon,a,b = causal_horizon_profile(index,second,windows[day][1],width,original,decision,step)
            cause = decision_obstruction(reason,horizon,b)
            label = reason+"|"+json.dumps(horizon,sort_keys=True,separators=(",",":"))
            old = reason+"|"+json.dumps((a,b),sort_keys=True,separators=(",",":"))
            counts[label] += 1
            causes[reason+"|"+cause] += 1
            prior_counts[old] += 1
            profiles.add((key,label))
            obstructions.add((key,reason+"|"+cause))
            prior_profiles.add((key,old))
    if sum(counts.values()) != sum(causes.values()) or sum(counts.values()) != sum(prior_counts.values()):
        raise ValueError("P1058_DENOMINATOR")
    return {"setups":len(pairs),"witness_exposures":sum(counts.values()),
            "unique_witnesses":len(keys),"blocker_exposures":blockers,"unique_blocker_days":len(days),
            "exposure_profiles":dict(sorted(counts.items())),
            "unique_witness_profiles":dict(sorted(Counter(v for _,v in profiles).items())),
            "exposure_obstructions":dict(sorted(causes.items())),
            "unique_witness_obstructions":dict(sorted(Counter(v for _,v in obstructions).items())),
            "prior_exposure_transitions":dict(sorted(prior_counts.items())),
            "prior_unique_witness_transitions":dict(sorted(Counter(v for _,v in prior_profiles).items()))}

def suffix_dependency_evidence(raw,commits,native,m5,h4,*,prior):
    """Integrate only exact prior P1049 cohorts, with no source or trade authority."""
    from tools.mfx_p1030_partial_price_evidence import m5_hour_prices,h4_bar_prices
    from tools.mfx_p940_full_d1_joint import M15
    from mfx_research.p232_delayed_middle_pairs import (
        MAX_FULL_HOURS,middle_pair_clock_census,decision_clock_coverage,
    )
    mp,hp = m5_hour_prices(raw,commits),h4_bar_prices(native)
    census = middle_pair_clock_census(commits,max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits,max_hours=MAX_FULL_HOURS)
    eligible = {i for i in census.private_eligible_indices if decisions[i].complete}
    pairs = tuple((end-3*M15,known) for known,end in commits)
    joint = tuple(p for i,p in enumerate(pairs) if i in eligible)
    result = {}
    for width in (1,2):
        out = {}
        for label,first,second,step in (("m5_only",m5,h4,H4),("h4_only",h4,m5,HOUR)):
            cohorts = {}
            for name,clocks in (("full",pairs),("m5_joint",joint)):
                value = horizon_census(first,second,mp,hp,width,clocks,step=step)
                old = prior["widths"][str(width)][label][name]
                for key in ("setups","witness_exposures","unique_witnesses",
                            "blocker_exposures","unique_blocker_days"):
                    if value[key] != old[key]:
                        raise ValueError("P1059_CENSUS_DRIFT")
                for key in ("exposure_transitions","unique_witness_transitions"):
                    if value.pop("prior_"+key) != old[key]:
                        raise ValueError("P1059_TRANSITION_DRIFT")
                cohorts[name] = value
            out[label] = cohorts
        result[str(width)] = out
    return {"widths":result,"fixed_horizon_is_not_actual_suffix_qualification":True,
            "missing_days_backfilled":False,"original_setup_reclassified":False,
            "source_admission":False,"numeric_policy_approved":False,
            "native_d1_calendar_qualified":False,"publisher_first_known_verified":False,
            "action":"NO_SIGNAL"}
