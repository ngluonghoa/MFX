"""P1150 original-clock D1 ordinal trend sensitivity to terminal-row exclusion.

Counterfactual only: no replacement vintage, maturity rule, or directional output.
"""
from collections import Counter

from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.p278_d1_vintage_research import _prices
from mfx_research.shared_pivot_selection import strict_pivot_indices
from mfx_research.shared_pivot_trend import trend_from_pivot_prices
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from tools.mfx_p940_full_d1_joint import M15, d1_state, vintage_pairs

_STATES = ("NOT_FRESH", "FULL_NO_CAPACITY", "CAPACITY_LOST",
           "DIRECTION_STABLE", "DIRECTION_REVERSED", "DIRECTION_LOST",
           "DIRECTION_GAINED", "BOTH_UNRESOLVED")


def _profile(prices, width):
    pivots = strict_pivot_indices(prices, width, width)
    highs = [prices[i][0] for i, kind in pivots if kind == "HIGH"]
    lows = [prices[i][1] for i, kind in pivots if kind == "LOW"]
    return len(highs) >= 2 and len(lows) >= 2, trend_from_pivot_prices(highs, lows)


def ordinal_terminal_sensitivity(commits, history, *, mode=MfxMode.RESEARCH):
    require_candidate_mode(mode)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    joint = {i for i in census.private_eligible_indices if decisions[i].complete}
    pairs = vintage_pairs(commits, history)
    totals = {w: Counter() for w in (1, 2)}
    subset = {w: Counter() for w in (1, 2)}
    for i, ((_, end), (snapshot, _)) in enumerate(zip(commits, pairs)):
        fresh = d1_state(snapshot, cutoff=end - 3 * M15) == "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED"
        prices = _prices(snapshot) if fresh else ()
        for w in (1, 2):
            if not fresh:
                outcome = "NOT_FRESH"
            else:
                cap, trend = _profile(prices, w)
                short_cap, short_trend = _profile(prices[:-1], w)
                if not cap:
                    outcome = "FULL_NO_CAPACITY"
                elif not short_cap:
                    outcome = "CAPACITY_LOST"
                elif trend == short_trend:
                    outcome = "BOTH_UNRESOLVED" if trend == "UNKNOWN" else "DIRECTION_STABLE"
                elif trend == "UNKNOWN":
                    outcome = "DIRECTION_GAINED"
                elif short_trend == "UNKNOWN":
                    outcome = "DIRECTION_LOST"
                else:
                    outcome = "DIRECTION_REVERSED"
            totals[w][outcome] += 1
            if i in joint:
                subset[w][outcome] += 1
    return {
        "schema": "MFX_P1150_ORDINAL_TERMINAL_SENSITIVITY_V1",
        "setups": len(commits), "joint_setups": len(joint),
        "widths": {str(w): {
            "full": {s: totals[w][s] for s in _STATES},
            "joint": {s: subset[w][s] for s in _STATES},
        } for w in (1, 2)},
        "terminal_exclusion_policy_selected": False,
        "original_context_replaced": False, "parameter_selected": False,
        "source_admission": False, "historical_oos_qualified": False,
        "may_publish_buy_sell": False, "may_trade": False, "action": "NO_SIGNAL",
    }
