"""Causal daily pivot deficit attribution; research only, never native D1."""
from collections import Counter
from datetime import timedelta
from mfx_research.p277_civil_day_research import _utc, _capacity
from mfx_research.shared_pivot_selection import strict_pivot_indices
from tools.mfx_p970_civil_day_evidence import (
    day_index, visible_day_suffix, agreed_days,
)
from tools.mfx_p940_full_d1_joint import M15
DAY = timedelta(days=1)


def _validate_suffix(rows, width):
    day_index(rows)
    if type(width) is not int or width not in (1, 2):
        raise ValueError("P990_WIDTH")
    if any(b.day-a.day != DAY for a,b in zip(rows, rows[1:])):
        raise ValueError("P990_GAP")


def candidate_reasons(rows, width):
    """Every interior position classified; ties/dual extremes never promoted."""
    _validate_suffix(rows, width)
    prices = tuple((r.prices[1], r.prices[2]) for r in rows)
    result = {}
    for i in range(width, len(rows)-width):
        hi, lo = prices[i]
        neighbors = prices[i-width:i]+prices[i+1:i+width+1]
        high = all(hi > h for h,_ in neighbors)
        low = all(lo < neighbor_low for _,neighbor_low in neighbors)
        if high and low:
            reason = "DUAL_EXTREME"
        elif high:
            reason = "HIGH"
        elif low:
            reason = "LOW"
        else:
            ht = all(hi >= h for h,_ in neighbors) and any(hi == h for h,_ in neighbors)
            lt = all(lo <= neighbor_low for _,neighbor_low in neighbors) and any(lo == neighbor_low for _,neighbor_low in neighbors)
            reason = "BOTH_TIE" if ht and lt else "HIGH_TIE" if ht else "LOW_TIE" if lt else "NEITHER"
        result[i] = reason
    if tuple((i,k) for i,k in result.items() if k in ("HIGH","LOW")) != strict_pivot_indices(prices,width,width):
        raise ValueError("P990_SELECTION_DRIFT")
    return result


def pivot_witness_clocks(rows, width, *, cutoff):
    """Causal availability is the maximum seal of all distinct witnesses."""
    _validate_suffix(rows,width)
    _utc(cutoff)
    if any(r.known>cutoff for r in rows):
        raise ValueError("P991_FUTURE_WITNESS")
    reasons=candidate_reasons(rows,width)
    return {(rows[i].day,k): max(r.known for r in rows[i-width:i+width+1])
            for i,k in reasons.items() if k in ("HIGH","LOW")}


def closed_grid_suffix(rows, *, cutoff):
    """Retrospective closed-grid only: never call this causal visibility."""
    _utc(cutoff)
    indexed=day_index(rows)
    day=cutoff.replace(hour=0,minute=0,second=0,microsecond=0)-DAY
    out=[]
    while day in indexed:
        out.append(indexed[day])
        day-=DAY
    return tuple(reversed(out))


def seal_exclusion(rows, *, cutoff):
    causal=visible_day_suffix(rows,cutoff=cutoff)
    closed=closed_grid_suffix(rows,cutoff=cutoff)
    if causal and closed[-len(causal):]!=causal:
        raise ValueError("P992_CAUSAL_GRID_DRIFT")
    return {"causal_rows":len(causal),"closed_grid_rows":len(closed),
            "late_seal_rows":sum(r.known>cutoff for r in closed),
            "excluded_rows":len(closed)-len(causal),
            "counterfactual_only":True}


def capacity_attribution(rows, width, *, cutoff):
    """Distinguish seal-limited capacity from genuinely scarce closed-grid geometry."""
    from tools.mfx_p980_civil_day_deficit import geometry_state
    causal=visible_day_suffix(rows,cutoff=cutoff)
    closed=closed_grid_suffix(rows,cutoff=cutoff)
    _validate_suffix(causal,width)
    _validate_suffix(closed,width)
    a,b=geometry_state(causal,width),geometry_state(closed,width)
    if a=="CAPACITY" and b!="CAPACITY":
        raise ValueError("P993_MONOTONE_SUFFIX_CAPACITY")
    cause=("CAUSAL_CAPACITY" if a=="CAPACITY" else
           "LATE_SEAL_CAPACITY" if b=="CAPACITY" else
           "CLOSED_GRID_ROW_SHORT" if b=="ROW_SHORT" else
           "CLOSED_GRID_GEOMETRY_SHORT")
    return {"causal_state":a,"closed_grid_state":b,"cause":cause,
            "counterfactual_only":True,"original_setup_reclassified":False}


def original_candidate_census(commits,m5_rows,h4_rows):
    """Partition interior candidate exposures by source, strict width and reason."""
    result={}
    sources=(("m5",m5_rows),("h4",h4_rows),("agreed",agreed_days(m5_rows,h4_rows)))
    for label,rows in sources:
        by_width={}
        for width in (1,2):
            counts=Counter()
            opportunities=0
            for _,end in commits:
                suffix=visible_day_suffix(rows,cutoff=end-3*M15)
                reasons=candidate_reasons(suffix,width)
                opportunities+=max(0,len(suffix)-2*width)
                counts.update(reasons.values())
            if sum(counts.values())!=opportunities:
                raise ValueError("P994_INTERIOR_DENOMINATOR")
            by_width[str(width)]={"setups":len(commits),"interior_exposures":opportunities,
                                 "reasons":dict(sorted(counts.items()))}
        result[label]=by_width
    return result


def source_pivot_identity(m5_rows,h4_rows, *, cutoff,width):
    """Compare exact causal pivot identities without substituting one source."""
    a=pivot_witness_clocks(visible_day_suffix(m5_rows,cutoff=cutoff),width,cutoff=cutoff)
    b=pivot_witness_clocks(visible_day_suffix(h4_rows,cutoff=cutoff),width,cutoff=cutoff)
    both=a.keys() & b.keys()
    return {"m5_only":len(a.keys()-b.keys()),"h4_only":len(b.keys()-a.keys()),
            "common":len(both),"m5_earlier":sum(a[k]<b[k] for k in both),
            "h4_earlier":sum(b[k]<a[k] for k in both),
            "same_seal":sum(a[k]==b[k] for k in both),
            "native_d1_replacement_authorized":False}


def witness_delay_summary(rows, width, *, cutoff):
    """Separate required right-neighbor closure from observed archive lag."""
    clocks=pivot_witness_clocks(rows,width,cutoff=cutoff)
    unit=timedelta(microseconds=1)
    lag=[(clock-day-(width+1)*DAY)//unit for (day,_),clock in clocks.items()]
    if any(x<0 for x in lag):
        raise ValueError("P996_PREMATURE_WITNESS")
    return {"pivots":len(lag),"right_closure_microseconds":(width+1)*DAY//unit,
            "archive_lag_min_microseconds":min(lag,default=None),
            "archive_lag_max_microseconds":max(lag,default=None),
            "archive_lag_sum_microseconds":sum(lag),"publisher_first_known_verified":False}


def pivot_identity_transition(rows, width, *, original, decision):
    """Compare actual sealed daily witnesses at two clocks, not final revised input."""
    _utc(original)
    _utc(decision)
    if decision<original:
        raise ValueError("P997_CLOCK_ORDER")
    a=pivot_witness_clocks(visible_day_suffix(rows,cutoff=original),width,cutoff=original)
    b=pivot_witness_clocks(visible_day_suffix(rows,cutoff=decision),width,cutoff=decision)
    retained=a.keys()&b.keys()
    if any(a[k]!=b[k] for k in retained):
        raise ValueError("P997_IMMUTABLE_WITNESS_DRIFT")
    return {"original_pivots":len(a),"decision_pivots":len(b),"retained":len(retained),
            "gained":len(b.keys()-a.keys()),"lost":len(a.keys()-b.keys()),
            "original_setup_reclassified":False}


def cohort_pivot_attribution(commits,m5_rows,h4_rows):
    """Join actual witness changes with seal/geometry causes for full and M5-joint cohorts."""
    from tools.mfx_p901_m5_full_evidence import visible_hours
    from mfx_research.p232_delayed_middle_pairs import (
        MAX_FULL_HOURS,middle_pair_clock_census,decision_clock_coverage,
    )
    if commits:
        visible_hours(commits,cutoff=commits[-1][0])
    census=middle_pair_clock_census(commits,max_hours=MAX_FULL_HOURS)
    decisions=decision_clock_coverage(commits,max_hours=MAX_FULL_HOURS)
    eligible={i for i in census.private_eligible_indices if decisions[i].complete}
    days=agreed_days(m5_rows,h4_rows)
    out={}
    for width in (1,2):
        stats={label:{"setups":0,"causes":Counter(),"pivots":Counter()}
               for label in ("full","m5_joint")}
        for i,(known,end) in enumerate(commits):
            original=end-3*M15
            cause=capacity_attribution(days,width,cutoff=original)["cause"]
            transition=pivot_identity_transition(days,width,original=original,decision=known)
            for label in (("full","m5_joint") if i in eligible else ("full",)):
                v=stats[label]
                v["setups"]+=1
                v["causes"][cause]+=1
                v["pivots"].update({k:n for k,n in transition.items() if k!="original_setup_reclassified"})
        for label,v in stats.items():
            if (sum(v["causes"].values())!=v["setups"] or
                    v["pivots"]["original_pivots"]!=v["pivots"]["retained"]+v["pivots"]["lost"] or
                    v["pivots"]["decision_pivots"]!=v["pivots"]["retained"]+v["pivots"]["gained"]):
                raise ValueError("P998_DENOMINATOR")
            v["causes"]=dict(sorted(v["causes"].items()))
            v["pivots"]=dict(sorted(v["pivots"].items()))
        out[str(width)]=stats
    return {"widths":out,"original_setup_reclassified":False,
            "counterfactual_source_selected":False}


def daily_pivot_deficit_evidence(commits,m5_rows,h4_rows, *, prior):
    """Reconcile new diagnostics to P989, emitting aggregates only."""
    from tools.mfx_p970_civil_day_evidence import proxy_decision_cohorts
    days=agreed_days(m5_rows,h4_rows)
    census=original_candidate_census(commits,m5_rows,h4_rows)
    cohort=cohort_pivot_attribution(commits,m5_rows,h4_rows)
    baseline=proxy_decision_cohorts(commits,m5_rows,h4_rows)
    source_identity={}
    witness_delays={}
    for width,name in ((1,"one_one"),(2,"two_two")):
        summary=Counter()
        delays=[]
        for _,end in commits:
            cutoff=end-3*M15
            comp=source_pivot_identity(m5_rows,h4_rows,cutoff=cutoff,width=width)
            summary.update({k:v for k,v in comp.items() if k!="native_d1_replacement_authorized"})
            suffix=visible_day_suffix(days,cutoff=cutoff)
            delays.append(witness_delay_summary(suffix,width,cutoff=cutoff))
        if summary["common"]!=summary["m5_earlier"]+summary["h4_earlier"]+summary["same_seal"]:
            raise ValueError("P999_SOURCE_IDENTITY_DRIFT")
        n=sum(d["pivots"] for d in delays)
        reasons=census["agreed"][str(width)]["reasons"]
        if n!=reasons.get("HIGH",0)+reasons.get("LOW",0):
            raise ValueError("P999_WITNESS_CENSUS_DRIFT")
        full=cohort["widths"][str(width)]["full"]
        joint=cohort["widths"][str(width)]["m5_joint"]
        if (full["setups"]!=len(commits) or joint["setups"]!=baseline["m5_joint"]["setups"]
                or full["causes"].get("CAUSAL_CAPACITY",0)!=prior["original_joint_geometry"][name].get("CAPACITY",0)
                or full["pivots"].get("original_pivots",0)!=n):
            raise ValueError("P999_BASELINE_DRIFT")
        source_identity[name]=dict(sorted(summary.items()))
        witness_delays[name]={"pivot_exposures":n,
            "archive_lag_min_microseconds":min((d["archive_lag_min_microseconds"] for d in delays
                                               if d["pivots"]),default=None),
            "archive_lag_max_microseconds":max((d["archive_lag_max_microseconds"] for d in delays
                                               if d["pivots"]),default=None),
            "archive_lag_sum_microseconds":sum(d["archive_lag_sum_microseconds"] for d in delays)}
    return {"candidate_census":census,"cohort_attribution":cohort,
            "source_identity":source_identity,"witness_delays":witness_delays,
            "publisher_first_known_verified":False,"native_d1_calendar_qualified":False,
            "source_admission":False,"numeric_policy_approved":False,"action":"NO_SIGNAL"}
