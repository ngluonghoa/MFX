"""Private partial-window constraint research, never a pivot or source admission."""
from tools.mfx_p980_civil_day_deficit import DAY
from tools.mfx_p1030_partial_price_evidence import observed_envelope


def visible_day_bounds(index, day, cutoff, step):
    """Only sealed observed extrema, independent of eventual missing slots."""
    from tools.mfx_p980_civil_day_deficit import day_occupancy
    occupancy = day_occupancy({k: v[0] for k, v in index.items()}, day, cutoff, step)
    obs = observed_envelope(index, day, cutoff, step, DAY//step)
    if obs["count"] != occupancy["visible"]:
        raise ValueError("P1040_COUNT_DRIFT")
    return (obs["count"] == occupancy["expected"], obs["high"], obs["low"])

def directional_constraint(center, neighbor, reason):
    """A complete side supplies an exact extremum; partial sides only one-sided bounds."""
    if reason not in ("HIGH", "LOW"):
        raise ValueError("P1041_REASON")
    i = 1 if reason == "HIGH" else 2
    a, b = center[i], neighbor[i]
    if a is None or b is None:
        return "UNOBSERVED"
    strict = a > b if reason == "HIGH" else a < b
    if neighbor[0] and strict:
        return "PROVEN_STRICT"
    if center[0] and not strict:
        return "REFUTED_STRICT"
    return "UNRESOLVED"

def flank_constraint(center, neighbors, reason):
    if not neighbors:
        raise ValueError("P1042_EMPTY_FLANK")
    states = tuple(directional_constraint(center, row, reason) for row in neighbors)
    return ("REFUTED" if "REFUTED_STRICT" in states else
            "PROVEN" if all(s == "PROVEN_STRICT" for s in states) else "UNRESOLVED")

def directional_window(bounds, width, reason):
    if type(width) is not int or width not in (1,2) or len(bounds) != 2*width+1:
        raise ValueError("P1043_WINDOW")
    center = bounds[width]
    left = flank_constraint(center, bounds[:width], reason)
    right = flank_constraint(center, bounds[width+1:], reason)
    combined = ("REFUTED" if "REFUTED" in (left,right) else
                "PROVEN" if left == right == "PROVEN" else "UNRESOLVED")
    return (left,right,combined)

def window_constraints(bounds, width):
    """Directional geometry is not a qualified pivot, even if both bounds prove it."""
    high = directional_window(bounds,width,"HIGH")
    low = directional_window(bounds,width,"LOW")
    state = ("DUAL_PROVEN" if high[2] == low[2] == "PROVEN" else
             "HIGH_ONLY_PROVEN" if high[2] == "PROVEN" and low[2] == "REFUTED" else
             "LOW_ONLY_PROVEN" if low[2] == "PROVEN" and high[2] == "REFUTED" else
             "NEITHER_PROVEN" if high[2] == low[2] == "REFUTED" else "UNRESOLVED")
    return {"high":high,"low":low,"geometry":state}

def local_constraint_profile(index, window, width, cutoff, step):
    """Use only counterpart observations in the exact required closed-day window."""
    if type(width) is not int or width not in (1,2) or len(window) != 2*width+1:
        raise ValueError("P1045_WINDOW")
    if any(b.day-a.day != DAY for a,b in zip(window,window[1:])):
        raise ValueError("P1045_WINDOW")
    bounds = tuple(visible_day_bounds(index,r.day,cutoff,step) for r in window)
    out = window_constraints(bounds,width)
    out["complete_days"] = sum(b[0] for b in bounds)
    out["center_state"] = ("COMPLETE" if bounds[width][0] else
                           "UNOBSERVED" if bounds[width][1] is None else "PARTIAL")
    return out

def local_with_suffix(index, rows, window, width, cutoff, step):
    from tools.mfx_p970_civil_day_evidence import day_index
    from tools.mfx_p990_daily_pivot_deficit import candidate_reasons
    from tools.mfx_p1000_pivot_witness_census import candidate_windows
    out = local_constraint_profile(index,window,width,cutoff,step)
    out["local_reason"] = "INCOMPLETE"
    out["suffix_visible"] = False
    if out["complete_days"] == len(window):
        indexed = day_index(rows)
        local = tuple(indexed.get(r.day) for r in window)
        if any(r is None or r.known > cutoff for r in local):
            raise ValueError("P1046_LOCAL_DRIFT")
        for row in local:
            b = visible_day_bounds(index,row.day,cutoff,step)
            if b[1:] != (row.prices[1],row.prices[2]):
                raise ValueError("P1046_LOCAL_DRIFT")
        reason = candidate_reasons(local,width)[width]
        expected = {"HIGH":"HIGH_ONLY_PROVEN","LOW":"LOW_ONLY_PROVEN",
                    "DUAL_EXTREME":"DUAL_PROVEN"}.get(reason,"NEITHER_PROVEN")
        if out["geometry"] != expected:
            raise ValueError("P1046_REASON_DRIFT")
        visible = candidate_windows(rows,width,cutoff=cutoff).get(window[width].day)
        if visible is not None and visible != (reason,local):
            raise ValueError("P1046_LOCAL_DRIFT")
        out["local_reason"] = reason
        out["suffix_visible"] = visible is not None
    return out

def constraint_transition(index, rows, window, width, original, decision, step):
    if decision < original:
        raise ValueError("P1047_CLOCK_ORDER")
    a,b = (local_with_suffix(index,rows,window,width,t,step) for t in (original,decision))
    if b["complete_days"] < a["complete_days"]:
        raise ValueError("P1047_BOUND_DRIFT")
    for direction in ("high","low"):
        for before,after in zip(a[direction],b[direction]):
            if before != "UNRESOLVED" and before != after:
                raise ValueError("P1047_BOUND_DRIFT")
    return a,b

def constraint_census(first, second, m5, h4, width, pairs, *, step):
    from collections import Counter
    from tools.mfx_p1000_pivot_witness_census import candidate_windows
    from tools.mfx_p1020_blocking_grid import blocker_events
    from tools.mfx_p980_civil_day_deficit import HOUR
    import json
    index = m5 if step == HOUR else h4
    mc,hc = ({k:v[0] for k,v in x.items()} for x in (m5,h4))
    keys,profiles,days = set(),set(),set()
    transitions = Counter()
    blockers = 0
    for original,decision in pairs:
        if decision < original:
            raise ValueError("P1047_CLOCK_ORDER")
        events = blocker_events(first,second,mc,hc,width,original,step)
        original_windows = candidate_windows(first,width,cutoff=original)
        for key,items in events.items():
            day,reason = key
            keys.add(key)
            blockers += len(items)
            days.update(d for _,d,_ in items)
            window = original_windows[day][1]
            a,b = constraint_transition(index,second,window,width,original,decision,step)
            label = reason+"|"+json.dumps((a,b),sort_keys=True,separators=(",",":"))
            transitions[label] += 1
            profiles.add((key,label))
    return {"setups":len(pairs),"witness_exposures":sum(transitions.values()),
            "unique_witnesses":len(keys),"blocker_exposures":blockers,
            "unique_blocker_days":len(days),
            "exposure_transitions":dict(sorted(transitions.items())),
            "unique_witness_transitions":dict(sorted(Counter(v for _,v in profiles).items()))}

def partial_window_evidence(raw,commits,native,m5,h4,*,prior):
    from tools.mfx_p1030_partial_price_evidence import m5_hour_prices,h4_bar_prices
    from tools.mfx_p980_civil_day_deficit import HOUR,H4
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
                value = constraint_census(first,second,mp,hp,width,clocks,step=step)
                old = prior["widths"][str(width)][label][name]
                for key in ("setups","witness_exposures","unique_witnesses",
                            "blocker_exposures","unique_blocker_days"):
                    if value[key] != old[key]:
                        raise ValueError("P1049_CENSUS_DRIFT")
                cohorts[name] = value
            out[label] = cohorts
        result[str(width)] = out
    return {"widths":result,"partial_pivot_confirmed":False,
            "missing_prices_reconstructed":False,"original_setup_reclassified":False,
            "source_admission":False,"numeric_policy_approved":False,
            "native_d1_calendar_qualified":False,"publisher_first_known_verified":False,
            "action":"NO_SIGNAL"}
