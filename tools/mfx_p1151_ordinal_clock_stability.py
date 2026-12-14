"""P1151: original-clock D1 ordinal trend transition research.

Use whole archive-visible vintages separately at setup and decision clocks.
Do not replace the frozen setup or infer a qualified trend.
"""
from collections import Counter

from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from tools.mfx_p940_full_d1_joint import M15, d1_state, vintage_pairs
from tools.mfx_p1144_option_b_ordinal_research import _ordinal_profile

_STATES = ("NEITHER_DIRECTION", "GAINED_DIRECTION", "LOST_DIRECTION",
           "STABLE_DIRECTION", "REVERSED_DIRECTION")


def _direction(snapshot, clock, width):
    if d1_state(snapshot, cutoff=clock) != "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED":
        return "UNKNOWN"
    capacity, trend = _ordinal_profile(snapshot, width)
    return trend if capacity else "UNKNOWN"


def _transition(before, after):
    if before == "UNKNOWN":
        return "NEITHER_DIRECTION" if after == "UNKNOWN" else "GAINED_DIRECTION"
    if after == "UNKNOWN":
        return "LOST_DIRECTION"
    return "STABLE_DIRECTION" if before == after else "REVERSED_DIRECTION"


def ordinal_clock_stability(commits, history, *, mode=MfxMode.RESEARCH):
    require_candidate_mode(mode)
    pairs = vintage_pairs(commits, history)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    joint = {i for i in census.private_eligible_indices if decisions[i].complete}
    widths = {}
    for width in (1, 2):
        full, eligible, changed = Counter(), Counter(), Counter()
        for i, ((decision, end), (a, b)) in enumerate(zip(commits, pairs)):
            outcome = _transition(_direction(a, end - 3 * M15, width),
                                  _direction(b, decision, width))
            full[outcome] += 1
            if i in joint:
                eligible[outcome] += 1
            if a != b:
                changed[outcome] += 1
        widths[str(width)] = {
            "full": {k: full[k] for k in _STATES},
            "joint": {k: eligible[k] for k in _STATES},
            "changed_vintage": {k: changed[k] for k in _STATES},
        }
    return {"schema": "MFX_P1151_ORDINAL_CLOCK_STABILITY_V1",
            "setups": len(commits), "joint_setups": len(joint),
            "changed_vintage_setups": sum(a != b for a, b in pairs),
            "widths": widths, "original_context_replaced": False,
            "parameter_selected": False, "source_admission": False,
            "historical_oos_qualified": False, "may_publish_buy_sell": False,
            "may_trade": False, "action": "NO_SIGNAL"}
