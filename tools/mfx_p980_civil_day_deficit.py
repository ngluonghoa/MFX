"""Private UTC civil-day deficit research; never native D1 or a signal."""
from datetime import timedelta
from mfx_research.p277_civil_day_research import START, _utc
from tools.mfx_p910_full_m5_readiness import _validate_raw
from tools.mfx_p901_m5_full_evidence import visible_hours

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
H4 = 4 * HOUR


def m5_slot_clocks(raw, commits):
    """Exact sealed archive hours, not a trading-session calendar."""
    _validate_raw(raw, commits)
    if commits:
        visible_hours(commits, cutoff=commits[-1][0])
    return {end-HOUR: known for known, end in commits
            if (end-HOUR).date() >= START}


def day_occupancy(clocks, day, cutoff, step):
    """Closed UTC day; separate eventual archive gaps from not-yet-sealed slots."""
    _utc(day)
    _utc(cutoff)
    if (day != day.replace(hour=0, minute=0, second=0, microsecond=0)
            or day+DAY > cutoff or step not in (HOUR, H4)):
        raise ValueError("P980_CLOSED_DAY_GRID_REQUIRED")
    slots = tuple(day+i*step for i in range(DAY//step))
    present = [clocks[s] for s in slots if s in clocks]
    for s in slots:
        if s in clocks:
            _utc(clocks[s])
            if clocks[s] < s+step:
                raise ValueError("P980_PREMATURE_SEAL")
    visible = sum(k <= cutoff for k in present)
    return {"expected": len(slots), "visible": visible,
            "later_sealed": len(present)-visible, "absent": len(slots)-len(present)}


def h4_slot_clocks(history):
    """Independent native immutable bar clocks; do not fill from M5."""
    from tools.mfx_p920_full_h4_readiness import native_visibility
    clocks = native_visibility(history)
    return {stamp: known for stamp, known in clocks.items() if stamp.date() >= START}


def h4_day_occupancy(history, day, cutoff):
    return day_occupancy(h4_slot_clocks(history), day, cutoff, H4)


def reconciled_complete_days(clocks, rows, *, step, now):
    """Check that every fully present closed grid maps to exactly one day row."""
    from tools.mfx_p970_civil_day_evidence import day_index
    _utc(now)
    if step not in (HOUR, H4):
        raise ValueError("P982_STEP")
    grouped = {}
    for stamp, known in clocks.items():
        _utc(stamp)
        _utc(known)
        if (stamp.minute or stamp.second or stamp.microsecond
                or stamp.hour % (step//HOUR) or known < stamp+step or known > now):
            raise ValueError("P982_SLOT_CLOCK")
        day = stamp.replace(hour=0)
        grouped.setdefault(day, []).append(known)
    expected = {d:max(ks) for d,ks in grouped.items()
                if d+DAY <= now and len(ks)==DAY//step}
    actual = {d:row.known for d,row in day_index(rows).items()}
    if expected != actual:
        raise ValueError("P982_DAILY_GRID_RECONCILIATION")
    return len(actual)


def day_state(clocks, day, cutoff, step):
    """Retrospective deficit labels never imply first-known or a session closure."""
    _utc(day)
    _utc(cutoff)
    if day.date() < START:
        return "BEFORE_ROOT"
    counts = day_occupancy(clocks,day,cutoff,step)
    if counts["absent"] == counts["expected"]:
        return "NO_ARCHIVE_SLOTS"
    if counts["absent"]:
        return "PARTIAL_ARCHIVE"
    if counts["later_sealed"]:
        return "FULL_GRID_NOT_YET_SEALED"
    return "COMPLETE_VISIBLE"


def previous_day(cutoff):
    _utc(cutoff)
    return cutoff.replace(hour=0,minute=0,second=0,microsecond=0)-DAY


def source_boundary(clocks, rows, cutoff, step):
    """Identify the first predecessor outside the exact P974 contiguous suffix."""
    from tools.mfx_p970_civil_day_evidence import visible_day_suffix
    suffix = visible_day_suffix(rows,cutoff=cutoff)
    boundary = previous_day(cutoff)-len(suffix)*DAY
    reason = day_state(clocks,boundary,cutoff,step)
    if reason == "COMPLETE_VISIBLE":
        raise ValueError("P984_BOUNDARY_DRIFT")
    return len(suffix), reason


def original_source_boundaries(commits, m5_clocks, h4_clocks, m5_rows, h4_rows):
    from collections import Counter
    from tools.mfx_p940_full_d1_joint import M15
    if commits:
        visible_hours(commits,cutoff=commits[-1][0])
    counts = {"m5":Counter(),"h4":Counter()}
    for _,end in commits:
        cutoff = end-3*M15
        for name,clocks,rows,step in (("m5",m5_clocks,m5_rows,HOUR),
                                     ("h4",h4_clocks,h4_rows,H4)):
            length, reason = source_boundary(clocks,rows,cutoff,step)
            counts[name][f"{length}|{reason}"] += 1
    if any(sum(c.values())!=len(commits) for c in counts.values()):
        raise ValueError("P984_DENOMINATOR")
    return {k:dict(sorted(v.items())) for k,v in counts.items()}


def joint_boundary(m5_clocks, h4_clocks, m5_rows, h4_rows, cutoff):
    from tools.mfx_p970_civil_day_evidence import (
        agreed_days, day_index, visible_day_suffix,
    )
    suffix = visible_day_suffix(agreed_days(m5_rows,h4_rows),cutoff=cutoff)
    day = previous_day(cutoff)-len(suffix)*DAY
    a = day_state(m5_clocks,day,cutoff,HOUR)
    b = day_state(h4_clocks,day,cutoff,H4)
    if a == b == "COMPLETE_VISIBLE":
        x,y = day_index(m5_rows).get(day),day_index(h4_rows).get(day)
        if x is None or y is None or x.prices == y.prices:
            raise ValueError("P985_JOINT_BOUNDARY_DRIFT")
        reason = "OHLC_MISMATCH"
    else:
        reason = a+"|"+b
    return len(suffix),reason


def paired_seal_summary(m5_rows,h4_rows):
    from tools.mfx_p970_civil_day_evidence import day_index
    a,b = day_index(m5_rows),day_index(h4_rows)
    common = sorted(a.keys() & b.keys())
    m5_lag,h4_lag = [],[]
    earlier = equal = later = 0
    for day in common:
        ma,ha = a[day].known,b[day].known
        m5_lag.append((ma-day-DAY)//timedelta(microseconds=1))
        h4_lag.append((ha-day-DAY)//timedelta(microseconds=1))
        earlier += int(ma<ha)
        equal += int(ma==ha)
        later += int(ma>ha)
    def span(values):
        return {"min_microseconds":min(values,default=None),
                "max_microseconds":max(values,default=None)}
    return {"paired_days":len(common),"m5_earlier":earlier,"same_seal":equal,
            "h4_earlier":later,"m5_archive_lag":span(m5_lag),
            "h4_archive_lag":span(h4_lag),"publisher_first_known_verified":False}


def geometry_state(rows, width):
    """Necessary interior-row count, followed by unchanged strict pivot rules."""
    from mfx_research.shared_pivot_selection import strict_pivot_indices
    from tools.mfx_p970_civil_day_evidence import day_index
    day_index(rows)
    if type(width) is not int or width not in (1,2):
        raise ValueError("P987_WIDTH")
    if len(rows)<2*width+4:
        return "ROW_SHORT"
    pivots = strict_pivot_indices(tuple((r.prices[1],r.prices[2]) for r in rows),width,width)
    high = sum(k=="HIGH" for _,k in pivots)>=2
    low = sum(k=="LOW" for _,k in pivots)>=2
    return "CAPACITY" if high and low else "LOW_SHORT" if high else "HIGH_SHORT" if low else "BOTH_SHORT"


def original_geometry(commits,m5_rows,h4_rows):
    from collections import Counter
    from tools.mfx_p940_full_d1_joint import M15
    from tools.mfx_p970_civil_day_evidence import agreed_days, agreed_capacity, visible_day_suffix
    days = agreed_days(m5_rows,h4_rows)
    expected = agreed_capacity(commits,m5_rows,h4_rows)
    result = {}
    for width,name in ((1,"one_one"),(2,"two_two")):
        counts = Counter()
        for (_,end),baseline in zip(commits,expected):
            rows = visible_day_suffix(days,cutoff=end-3*M15)
            state = geometry_state(rows,width)
            if (state=="CAPACITY") != baseline[name]:
                raise ValueError("P987_CAPACITY_DRIFT")
            counts[state]+=1
        if sum(counts.values())!=len(commits):
            raise ValueError("P987_DENOMINATOR")
        result[name]=dict(sorted(counts.items()))
    return result


def boundary_transitions(commits,m5_clocks,h4_clocks,m5_rows,h4_rows):
    from collections import Counter
    from tools.mfx_p940_full_d1_joint import M15
    from mfx_research.p232_delayed_middle_pairs import (
        MAX_FULL_HOURS,middle_pair_clock_census,decision_clock_coverage,
    )
    census=middle_pair_clock_census(commits,max_hours=MAX_FULL_HOURS)
    decisions=decision_clock_coverage(commits,max_hours=MAX_FULL_HOURS)
    eligible={i for i in census.private_eligible_indices if decisions[i].complete}
    full,joint=Counter(),Counter()
    for i,(known,end) in enumerate(commits):
        n,a=joint_boundary(m5_clocks,h4_clocks,m5_rows,h4_rows,end-3*M15)
        m,b=joint_boundary(m5_clocks,h4_clocks,m5_rows,h4_rows,known)
        direction="GAINED" if m>n else "REDUCED" if m<n else "SAME_LENGTH"
        key=f"{n}:{a}>{m}:{b}|{direction}"
        full[key]+=1
        if i in eligible:
            joint[key]+=1
    if sum(full.values())!=len(commits) or sum(joint.values())!=len(eligible):
        raise ValueError("P988_DENOMINATOR")
    return {"full":{"setups":len(commits),"transitions":dict(sorted(full.items()))},
            "m5_joint":{"setups":len(eligible),"transitions":dict(sorted(joint.items()))},
            "original_setup_reclassified":False}


def daily_deficit_evidence(raw,commits,native,m5_rows,h4_rows,*,now):
    """Aggregate only; no new source, session, numeric policy or signal authority."""
    from tools.mfx_p970_civil_day_evidence import daily_parity,proxy_decision_cohorts
    m5=m5_slot_clocks(raw,commits)
    h4=h4_slot_clocks(native)
    m5_days=reconciled_complete_days(m5,m5_rows,step=HOUR,now=now)
    h4_days=reconciled_complete_days(h4,h4_rows,step=H4,now=now)
    seals=paired_seal_summary(m5_rows,h4_rows)
    if seals["paired_days"]!=daily_parity(m5_rows,h4_rows)["common"]:
        raise ValueError("P989_PAIR_DRIFT")
    transition=boundary_transitions(commits,m5,h4,m5_rows,h4_rows)
    baseline=proxy_decision_cohorts(commits,m5_rows,h4_rows)
    if any(transition[k]["setups"]!=baseline[k]["setups"] for k in ("full","m5_joint")):
        raise ValueError("P989_COHORT_DRIFT")
    return {"m5_complete_days":m5_days,"h4_complete_days":h4_days,
            "original_source_boundaries":original_source_boundaries(commits,m5,h4,m5_rows,h4_rows),
            "paired_archive_seals":seals,"original_joint_geometry":original_geometry(commits,m5_rows,h4_rows),
            "joint_boundary_transitions":transition,"publisher_first_known_verified":False,
            "native_d1_calendar_qualified":False,"source_admission":False,
            "numeric_policy_approved":False,"action":"NO_SIGNAL"}
