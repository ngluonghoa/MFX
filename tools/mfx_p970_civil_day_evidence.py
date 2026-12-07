"""Full-rooted civil-day proxy evidence, never native D1."""
from datetime import datetime, timedelta
from dataclasses import dataclass
from decimal import Decimal
from mfx_cache.td_m5_codec import _price
from mfx_research.p277_civil_day_research import START
from tools.mfx_p910_full_m5_readiness import _validate_raw
from tools.mfx_p901_m5_full_evidence import visible_hours

DAY = timedelta(days=1)
HOUR = timedelta(hours=1)


@dataclass(frozen=True, slots=True)
class DayEvidence:
    day: datetime
    known: datetime
    prices: tuple[Decimal, Decimal, Decimal, Decimal]


def _ohlc(bar):
    o, h, low, c = (_price(v, "civil_day") for v in
                    (bar.open, bar.high, bar.low, bar.close))
    if low > min(o, c) or h < max(o, c) or low > h:
        raise ValueError("P970_INVALID_OHLC")
    return o, h, low, c


def m5_days(raw, commits):
    """All verified hours, not the legacy 256-hour suffix; no partial day."""
    _validate_raw(raw, commits)
    if commits:
        visible_hours(commits, cutoff=commits[-1][0])
    groups = {}
    for i, (known, end) in enumerate(commits):
        start = end - HOUR
        if start.date() < START:
            continue
        day = start.replace(hour=0)
        groups.setdefault(day, []).append(
            (start, known, tuple(_ohlc(b) for b in raw[12*i:12*(i+1)])))
    days = []
    for day, hours in sorted(groups.items()):
        if tuple(x[0] for x in hours) != tuple(day+i*HOUR for i in range(24)):
            continue
        rows = tuple(row for _, _, bars in hours for row in bars)
        days.append(DayEvidence(day, max(x[1] for x in hours),
                                (rows[0][0], max(x[1] for x in rows),
                                 min(x[2] for x in rows), rows[-1][3])))
    return tuple(days)


def h4_days(history):
    from tools.mfx_p920_full_h4_readiness import native_visibility
    from tools.mfx_h4_source_coverage import _native_label
    clocks = native_visibility(history)
    groups = {}
    for _, bars in history:
        for bar in bars:
            start = _native_label(bar.native_open_label)
            if start.date() < START:
                continue
            groups.setdefault(start.replace(hour=0), []).append(
                (start, clocks[start], _ohlc(bar)))
    days = []
    for day, rows in sorted(groups.items()):
        if tuple(x[0] for x in rows) != tuple(day+4*i*HOUR for i in range(6)):
            continue
        prices = tuple(x[2] for x in rows)
        days.append(DayEvidence(day, max(x[1] for x in rows),
                                (prices[0][0], max(x[1] for x in prices),
                                 min(x[2] for x in prices), prices[-1][3])))
    return tuple(days)


def daily_parity(m5, h4):
    a, b = day_index(m5), day_index(h4)
    common = a.keys() & b.keys()
    fields = ("open", "high", "low", "close")
    return {"m5_only": len(a.keys()-b.keys()), "h4_only": len(b.keys()-a.keys()),
            "common": len(common),
            "exact": sum(a[d].prices == b[d].prices for d in common),
            "mismatch": sum(a[d].prices != b[d].prices for d in common),
            "differing_fields": {f: sum(a[d].prices[i] != b[d].prices[i] for d in common)
                                 for i, f in enumerate(fields)},
            "native_d1_comparable": False}


def day_index(days):
    from mfx_research.p277_civil_day_research import _utc
    if type(days) is not tuple:
        raise ValueError("P973_DAY_TUPLE")
    result = {}
    previous = None
    for row in days:
        if type(row) is not DayEvidence:
            raise ValueError("P973_DAY_TYPE")
        _utc(row.day)
        _utc(row.known)
        if (row.day != row.day.replace(hour=0, minute=0, second=0, microsecond=0)
                or row.known < row.day+DAY or (previous is not None and row.day <= previous)
                or type(row.prices) is not tuple or len(row.prices) != 4
                or any(type(x) is not Decimal or not x.is_finite() or x <= 0
                       for x in row.prices)):
            raise ValueError("P973_DAY_IDENTITY_CLOCK")
        o, hi, lo, c = row.prices
        if lo > min(o, c) or hi < max(o, c) or lo > hi:
            raise ValueError("P973_DAY_OHLC")
        result[row.day] = row
        previous = row.day
    return result


def paired_day_clocks(m5, h4):
    a, b = day_index(m5), day_index(h4)
    common = sorted(a.keys() & b.keys())
    return tuple((day, max(a[day].known, b[day].known), a[day].prices == b[day].prices)
                 for day in common)


def visible_day_suffix(days, *, cutoff):
    from mfx_research.p277_civil_day_research import _utc
    _utc(cutoff)
    indexed = day_index(days)
    day = cutoff.replace(hour=0, minute=0, second=0, microsecond=0)-DAY
    rows = []
    while day in indexed and indexed[day].known <= cutoff:
        rows.append(indexed[day])
        day -= DAY
    return tuple(reversed(rows))


def suffix_capacity(rows):
    from mfx_research.p277_civil_day_research import _capacity
    prices = tuple((r.prices[1],r.prices[2]) for r in rows)
    return {"days": len(rows), "one_one": _capacity(prices,1),
            "two_two": _capacity(prices,2)}


def independent_capacity(commits, m5, h4):
    from tools.mfx_p940_full_d1_joint import M15
    if commits:
        visible_hours(commits, cutoff=commits[-1][0])
    return tuple((suffix_capacity(visible_day_suffix(m5, cutoff=end-3*M15)),
                  suffix_capacity(visible_day_suffix(h4, cutoff=end-3*M15)))
                 for _, end in commits)


def agreed_days(m5, h4):
    a, b = day_index(m5), day_index(h4)
    return tuple(DayEvidence(d, max(a[d].known,b[d].known),a[d].prices)
                 for d in sorted(a.keys() & b.keys()) if a[d].prices == b[d].prices)


def agreed_capacity(commits, m5, h4):
    from tools.mfx_p940_full_d1_joint import M15
    if commits:
        visible_hours(commits, cutoff=commits[-1][0])
    days = agreed_days(m5,h4)
    return tuple(suffix_capacity(visible_day_suffix(days, cutoff=end-3*M15))
                 for _,end in commits)


def native_proxy_exposure(commits, history, m5, h4):
    from collections import Counter
    from tools.mfx_p940_full_d1_joint import vintage_pairs, d1_state, M15
    from mfx_research.p278_d1_vintage_research import _prices, _capacity
    pairs = vintage_pairs(commits, history)
    independent = independent_capacity(commits,m5,h4)
    agreed = agreed_capacity(commits,m5,h4)
    counts = Counter()
    for (_,end),(native,_),(a,b),both in zip(commits,pairs,independent,agreed):
        state = d1_state(native,cutoff=end-3*M15)
        capacity = native is not None and _capacity(_prices(native),1)
        key = "|".join((state, "D1_CAPACITY" if capacity else "D1_NO_CAPACITY",
                        "M5_CAPACITY" if a["one_one"] else "M5_NO_CAPACITY",
                        "H4_CAPACITY" if b["one_one"] else "H4_NO_CAPACITY",
                        "AGREED_CAPACITY" if both["one_one"] else "AGREED_NO_CAPACITY"))
        counts[key] += 1
    if sum(counts.values()) != len(commits):
        raise ValueError("P977_DENOMINATOR")
    return {"setups":len(commits),"joint_states":dict(sorted(counts.items())),
            "native_d1_replacement_authorized":False}


def proxy_decision_cohorts(commits, m5, h4):
    from collections import Counter
    from mfx_research.p232_delayed_middle_pairs import (
        MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
    )
    census = middle_pair_clock_census(commits,max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits,max_hours=MAX_FULL_HOURS)
    eligible = {i for i in census.private_eligible_indices if decisions[i].complete}
    days = agreed_days(m5,h4)
    original = agreed_capacity(commits,m5,h4)

    def summarize(indices):
        counts = Counter()
        for i in indices:
            before = original[i]["one_one"]
            after = suffix_capacity(visible_day_suffix(days,cutoff=commits[i][0]))["one_one"]
            counts["retained" if before and after else "original_only" if before
                   else "decision_only" if after else "neither"] += 1
        keys = ("retained","original_only","decision_only","neither")
        if sum(counts[k] for k in keys) != len(indices):
            raise ValueError("P978_DENOMINATOR")
        return {"setups":len(indices),**{k:counts[k] for k in keys}}
    return {"full":summarize(range(len(commits))),"m5_joint":summarize(eligible),
            "original_setup_reclassified":False}
