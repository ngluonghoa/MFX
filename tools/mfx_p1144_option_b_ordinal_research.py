"""P1144: private Option B ordinal trend research on original setup clocks.

Only whole SHA-audited revised D1 vintages are used. Ordinal neighbors do
not establish market sessions or publisher first-known. No directional
outputs, individual identities, parameter selection, or production claims.
"""
from collections import Counter

from mfx_research.p228_pretrigger_native import calculate_pretrigger_native
from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.p278_d1_vintage_research import _prices
from mfx_research.shared_pivot_selection import strict_pivot_indices
from mfx_research.shared_pivot_trend import trend_from_pivot_prices
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from tools.mfx_p940_full_d1_joint import (
    M15, d1_state, setup_capacity_exposure, vintage_pairs,
)

_WIDTHS = (1, 2)
_STATES = (
    "NO_ORDINAL_CAPACITY", "NOT_FRESH", "D1_MIXED_OR_EQUAL",
    "H4_UNKNOWN", "ALIGNED", "OPPOSED",
)


def _ordinal_profile(snapshot, width):
    """Private calculation only: same strict pivots and trend as shared engine."""
    if type(width) is not int or width not in _WIDTHS:
        raise ValueError("P1144_EXACT_RESEARCH_WIDTH_REQUIRED")
    if snapshot is None:
        return False, "UNKNOWN"
    prices = _prices(snapshot)
    pivots = strict_pivot_indices(prices, width, width)
    highs = [prices[i][0] for i, kind in pivots if kind == "HIGH"]
    lows = [prices[i][1] for i, kind in pivots if kind == "LOW"]
    return (len(highs) >= 2 and len(lows) >= 2,
            trend_from_pivot_prices(highs, lows))


def observed_ordinal_trend_research(commits, native, history, *,
                                    mode=MfxMode.RESEARCH):
    """Compare private D1 ordinal structure to actual native H4, not a signal.

    Use original P232 setup clocks only; a later uploaded vintage cannot
    improve a prior setup. Both widths are fixed research comparisons.
    M5 joint membership uses the established precursor and decision clocks.
    No prices, trend directions, hashes, or timestamps enter public results.
    """
    require_candidate_mode(mode)
    pairs = vintage_pairs(commits, history)
    baseline = setup_capacity_exposure(commits, history)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    m5_joint = {i for i in census.private_eligible_indices if decisions[i].complete}
    totals = {w: Counter() for w in _WIDTHS}
    joint = {w: Counter() for w in _WIDTHS}
    distinct = {w: set() for w in _WIDTHS}
    for i, ((decision, end), (snapshot, _)) in enumerate(zip(commits, pairs)):
        cutoff = end - 3 * M15
        state = d1_state(snapshot, cutoff=cutoff)
        profiles = {w: _ordinal_profile(snapshot, w) for w in _WIDTHS}
        h4 = "UNKNOWN"
        if (state == "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED"
                and any(cap and trend != "UNKNOWN" for cap, trend in profiles.values())):
            visible = tuple((known, bars) for known, bars in native if known <= cutoff)
            receipt = calculate_pretrigger_native(visible, (), cutoff=cutoff,
                                                  decision=decision)
            if (receipt.cutoff_utc != cutoff or receipt.action != "NO_SIGNAL"
                    or receipt.may_publish_buy_sell or receipt.may_trade
                    or receipt.numeric_policy_approved or receipt.d1_calendar_qualified
                    or receipt.publisher_first_known_verified
                    or receipt.h4_trend not in ("UP", "DOWN", "UNKNOWN")
                    or (receipt.h4_trend != "UNKNOWN"
                        and receipt.h4_status != "PRETRIGGER_H4_DRAFT_STRUCTURE_COMPUTED")):
                raise ValueError("P1144_H4_RESEARCH_AUTHORITY_DRIFT")
            h4 = receipt.h4_trend
        for width, (capacity, trend) in profiles.items():
            if not capacity:
                outcome = "NO_ORDINAL_CAPACITY"
            elif state != "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED":
                outcome = "NOT_FRESH"
            else:
                distinct[width].add(snapshot.identity)
                outcome = ("D1_MIXED_OR_EQUAL" if trend == "UNKNOWN" else
                           "H4_UNKNOWN" if h4 == "UNKNOWN" else
                           "ALIGNED" if h4 == trend else "OPPOSED")
            totals[width][outcome] += 1
            if i in m5_joint:
                joint[width][outcome] += 1
    result = {}
    for width, key in ((1, "one_one"), (2, "two_two")):
        full, subset = totals[width], joint[width]
        if (sum(full.values()) != len(commits) or sum(subset.values()) != len(m5_joint)
                or any(subset[s] > full[s] for s in _STATES)
                or len(commits) - full["NO_ORDINAL_CAPACITY"] != baseline[key + "_full"]):
            raise ValueError("P1144_ORDINAL_COHORT_RECONCILIATION")
        result[str(width)] = {
            "full": {s: full[s] for s in _STATES},
            "m5_joint": {s: subset[s] for s in _STATES},
            "distinct_fresh_capacity_vintages": len(distinct[width]),
        }
    return {"setups": len(commits), "m5_joint_setups": len(m5_joint),
            "widths": result, "original_setup_reclassified": False,
            "independent_samples_inferred": False,
            "parameter_selected": False, "native_d1_calendar_qualified": False,
            "publisher_first_known_verified": False, "source_admission": False,
            "numeric_policy_approved": False, "historical_oos_qualified": False,
            "may_publish_buy_sell": False, "may_trade": False, "action": "NO_SIGNAL"}
