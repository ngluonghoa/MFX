"""P1152 exact revision exposure of original ordinal pivot support.

Include the last two highs/lows and their left/right witnesses. Later
vintages are observations only; never replace frozen input or select policy.
"""
from collections import Counter

from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.p278_d1_vintage_research import _prices
from mfx_research.shared_pivot_selection import strict_pivot_indices
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from tools.mfx_p940_full_d1_joint import M15, d1_state, vintage_pairs

_STATES = ("NO_ORIGINAL_CAPACITY", "SUPPORT_UNCHANGED",
           "SUPPORT_REVISED", "SUPPORT_REMOVED", "SUPPORT_REVISED_AND_REMOVED")


def _support(snapshot, width):
    pivots = strict_pivot_indices(_prices(snapshot), width, width)
    highs = [i for i, kind in pivots if kind == "HIGH"]
    lows = [i for i, kind in pivots if kind == "LOW"]
    if min(len(highs), len(lows)) < 2:
        return set()
    indices = {j for i in highs[-2:] + lows[-2:]
               for j in range(i - width, i + width + 1)}
    return {snapshot.rows[i].native_open_label for i in indices}


def pivot_support_revision(commits, history, *, mode=MfxMode.RESEARCH):
    require_candidate_mode(mode)
    pairs = vintage_pairs(commits, history)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    joint = {i for i in census.private_eligible_indices if decisions[i].complete}
    result = {}
    for width in (1, 2):
        full, subset = Counter(), Counter()
        counts = Counter()
        for i, ((_, end), (original, decision)) in enumerate(zip(commits, pairs)):
            support = (_support(original, width)
                       if d1_state(original, cutoff=end - 3 * M15)
                       == "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED" else set())
            if not support:
                state = "NO_ORIGINAL_CAPACITY"
            else:
                before = {r.native_open_label: r.sha256() for r in original.rows}
                after = {r.native_open_label: r.sha256() for r in decision.rows} if decision else {}
                missing = support - after.keys()
                changed = {k for k in support & after.keys() if before[k] != after[k]}
                counts["support_rows"] += len(support)
                counts["changed_rows"] += len(changed)
                counts["removed_rows"] += len(missing)
                counts["unchanged_rows"] += len(support) - len(changed) - len(missing)
                state = ("SUPPORT_REVISED_AND_REMOVED" if changed and missing else
                         "SUPPORT_REVISED" if changed else "SUPPORT_REMOVED" if missing else
                         "SUPPORT_UNCHANGED")
            full[state] += 1
            if i in joint:
                subset[state] += 1
        result[str(width)] = {
            "full": {k: full[k] for k in _STATES},
            "joint": {k: subset[k] for k in _STATES},
            "support_row_exposures": {k: counts[k] for k in
                                      ("support_rows", "changed_rows", "removed_rows", "unchanged_rows")},
        }
    return {"schema": "MFX_P1152_PIVOT_SUPPORT_REVISION_V1",
            "setups": len(commits), "joint_setups": len(joint), "widths": result,
            "original_context_replaced": False, "maturity_policy_selected": False,
            "source_admission": False, "historical_oos_qualified": False,
            "may_publish_buy_sell": False, "may_trade": False, "action": "NO_SIGNAL"}
