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

def critical_burden(local, bridge, original, decision):
    """No all-dependency deadline when any required day lacks archived slots."""
    from tools.mfx_p1050_suffix_dependencies import critical_seal
    if decision < original:
        raise ValueError("P1063_CLOCK_ORDER")
    seal, role = critical_seal(local,bridge)
    if seal is None:
        return {"role":role,"critical_days":None,"closure_lag_us":None,
                "original_remaining_us":None,"decision_remaining_us":None}
    unit = timedelta(microseconds=1)
    latest_close = max(day+DAY for day,_,_ in local+bridge)
    if seal < latest_close:
        raise ValueError("P1063_SEAL_DRIFT")
    return {"role":role,"critical_days":sum(seal_cohorts(local,bridge)[seal].values()),
            "closure_lag_us":(seal-latest_close)//unit,
            "original_remaining_us":max(0,(seal-original)//unit),
            "decision_remaining_us":max(0,(seal-decision)//unit)}

def cohort_clearance(local, bridge, original, decision):
    """Exact seal cohorts, with independent day multiplicity and no raw clocks."""
    if decision < original:
        raise ValueError("P1064_CLOCK_ORDER")
    cohorts = seal_cohorts(local,bridge)
    result = {k:{"cohorts":0,"local_days":0,"bridge_days":0}
              for k in ("already_visible","cleared","still_late")}
    for seal,counts in cohorts.items():
        key = ("already_visible" if seal <= original else
               "cleared" if seal <= decision else "still_late")
        result[key]["cohorts"] += 1
        result[key]["local_days"] += counts["local"]
        result[key]["bridge_days"] += counts["bridge"]
    return result

def slot_burden_transition(local,bridge,later_local,later_bridge,clocks,original,decision,step):
    """Slot custody is immutable for original days; moving horizon is separate."""
    fixed = later_bridge[:len(bridge)]
    added = later_bridge[len(bridge):]
    result = {}
    for role,before,after in (("local",local,later_local),("bridge",bridge,fixed)):
        if tuple(row[0] for row in before) != tuple(row[0] for row in after):
            raise ValueError("P1065_IDENTITY_DRIFT")
        a = dependency_slot_burden(before,clocks,original,step)
        b = dependency_slot_burden(after,clocks,decision,step)
        gained = b["visible"]-a["visible"]
        if (a["expected"] != b["expected"] or a["absent"] != b["absent"] or gained < 0
                or a["later_sealed"]-b["later_sealed"] != gained):
            raise ValueError("P1065_SLOT_DRIFT")
        result[role] = {"original":a,"decision":b,"newly_visible":gained}
    result["added"] = dependency_slot_burden(added,clocks,decision,step)
    return result

def reconcile_cohort_days(clearance,horizon):
    """Day counts are not cohort counts and incomplete days cannot have full seals."""
    for role,original,decision in (("local","original_local","decision_local"),
                                   ("bridge","original_bridge","decision_fixed_bridge")):
        key = role+"_days"
        a,b = horizon[original],horizon[decision]
        visible = clearance["already_visible"][key]
        cleared = clearance["cleared"][key]
        late = clearance["still_late"][key]
        if (visible != a["states"].get("COMPLETE_VISIBLE",0)
                or cleared+late != a["late_days"]
                or visible+cleared != b["states"].get("COMPLETE_VISIBLE",0)
                or late != b["late_days"]
                or visible+cleared+late+a["missing_days"] != a["days"]
                or a["missing_days"] != b["missing_days"]):
            raise ValueError("P1066_COHORT_DRIFT")

def burden_profile(index,rows,window,width,reason,original,decision,step):
    """Retain fixed-horizon cause; never impute missing prices or promote pivot."""
    from tools.mfx_p1050_suffix_dependencies import (
        causal_horizon_profile,decision_obstruction,fixed_horizon_dependencies,
    )
    clocks = {k:v[0] for k,v in index.items()}
    horizon,_,after = causal_horizon_profile(index,rows,window,width,original,decision,step)
    local,bridge = fixed_horizon_dependencies(window,rows,clocks,original,step)
    later_local,later_bridge = fixed_horizon_dependencies(window,rows,clocks,decision,step)
    clearance = cohort_clearance(local,bridge,original,decision)
    reconcile_cohort_days(clearance,horizon)
    profile = {"slots":slot_burden_transition(local,bridge,later_local,later_bridge,
                                            clocks,original,decision,step),
               "local_deficit_runs":list(deficit_runs(local)),
               "bridge_deficit_runs":list(deficit_runs(bridge)),
               "added_deficit_runs":list(deficit_runs(later_bridge[len(bridge):])),
               "critical":critical_burden(local,bridge,original,decision),
               "seal_clearance":clearance,
               "obstruction":decision_obstruction(reason,horizon,after)}
    return profile,horizon,local,bridge

def burden_census(first,second,m5,h4,width,pairs,*,step):
    """Aggregate repeated witness dependencies and independent archive identities."""
    import json
    from tools.mfx_p1000_pivot_witness_census import candidate_windows
    from tools.mfx_p1020_blocking_grid import blocker_events
    index = m5 if step == HOUR else h4
    mc,hc = ({k:v[0] for k,v in x.items()} for x in (m5,h4))
    witnesses,days,seals,blocker_days,profiles,old_profiles = set(),set(),set(),set(),set(),set()
    counts,causes,old_counts,burden = Counter(),Counter(),Counter(),Counter()
    blocker_exposures = 0
    for original,decision in pairs:
        if decision < original:
            raise ValueError("P1064_CLOCK_ORDER")
        events = blocker_events(first,second,mc,hc,width,original,step)
        windows = candidate_windows(first,width,cutoff=original)
        for key,items in events.items():
            day,reason = key
            witnesses.add(key)
            blocker_exposures += len(items)
            blocker_days.update(d for _,d,_ in items)
            p,horizon,local,bridge = burden_profile(index,second,windows[day][1],
                                                     width,reason,original,decision,step)
            label = reason+"|"+json.dumps(p,sort_keys=True,separators=(",",":"))
            old = reason+"|"+json.dumps(horizon,sort_keys=True,separators=(",",":"))
            counts[label] += 1
            old_counts[old] += 1
            causes[reason+"|"+p["obstruction"]] += 1
            profiles.add((key,label))
            old_profiles.add((key,old))
            days.update(d for d,_,_ in local+bridge)
            seals.update(seal_cohorts(local,bridge))
            for role,deps in (("local",local),("bridge",bridge)):
                burden[role+"_day_exposures"] += len(deps)
                burden[role+"_missing_slot_exposures"] += p["slots"][role]["original"]["absent"]
                burden[role+"_late_slot_exposures"] += p["slots"][role]["original"]["later_sealed"]
                burden[role+"_newly_visible_slot_exposures"] += p["slots"][role]["newly_visible"]
            burden["fixed_seal_cohort_exposures"] += sum(v["cohorts"] for v in p["seal_clearance"].values())
    if sum(counts.values()) != sum(causes.values()) or sum(counts.values()) != sum(old_counts.values()):
        raise ValueError("P1068_DENOMINATOR")
    return {"setups":len(pairs),"witness_exposures":sum(counts.values()),
            "unique_witnesses":len(witnesses),"blocker_exposures":blocker_exposures,
            "unique_blocker_days":len(blocker_days),"unique_fixed_dependency_days":len(days),
            "unique_fixed_seal_cohorts":len(seals),"burden":dict(sorted(burden.items())),
            "exposure_obstructions":dict(sorted(causes.items())),
            "exposure_profiles":dict(sorted(counts.items())),
            "unique_witness_profiles":dict(sorted(Counter(v for _,v in profiles).items())),
            "prior_exposure_profiles":dict(sorted(old_counts.items())),
            "prior_unique_witness_profiles":dict(sorted(Counter(v for _,v in old_profiles).items()))}

def dependency_seal_evidence(raw,commits,native,m5,h4,*,prior):
    """Exact P1059 census reconciliation, with independent source denominators."""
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
                value = burden_census(first,second,mp,hp,width,clocks,step=step)
                old = prior["widths"][str(width)][label][name]
                for key in ("setups","witness_exposures","unique_witnesses","blocker_exposures",
                            "unique_blocker_days","exposure_obstructions"):
                    if value[key] != old[key]:
                        raise ValueError("P1069_CENSUS_DRIFT")
                for key in ("exposure_profiles","unique_witness_profiles"):
                    if value.pop("prior_"+key) != old[key]:
                        raise ValueError("P1069_PROFILE_DRIFT")
                cohorts[name] = value
            out[label] = cohorts
        result[str(width)] = out
    return {"widths":result,"archive_seal_is_not_publisher_first_known":True,
            "missing_slots_backfilled":False,"original_setup_reclassified":False,
            "source_admission":False,"numeric_policy_approved":False,
            "native_d1_calendar_qualified":False,"publisher_first_known_verified":False,
            "action":"NO_SIGNAL"}
