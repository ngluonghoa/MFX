"""P1160 exact same-setup original D1 ordinal capacity and buffer outcomes."""
from collections import Counter

from mfx_research.p230_private_boundary_path import (
    BUFFERS, evaluate_private_buffered_invalidation, summarize_private_buffer_research,
)
from mfx_research.unified_modes import MfxMode
from tools.mfx_p940_full_d1_joint import M15, d1_state, vintage_pairs
from tools.mfx_p1144_option_b_ordinal_research import _ordinal_profile
from tools.mfx_p1157_buffer_transition import state_name

_STATES = ("INVALIDATED", "INTACT_OBSERVED_GRID", "UNKNOWN")
_D1 = ("NO_CAPACITY", "NOT_FRESH", "MIXED_OR_EQUAL", "DIRECTION_PRESENT")


def buffer_d1_joint(boundaries, commits, history, selected, *, mode=MfxMode.RESEARCH):
    baseline = summarize_private_buffer_research(boundaries, mode=mode)
    pairs = vintage_pairs(commits, history)
    if (type(selected) is not tuple or len(selected) != len(boundaries)
            or any(type(i) is not int or not 0 <= i < len(commits) for i in selected)
            or tuple(sorted(set(selected))) != selected):
        raise ValueError("P1146_BUFFER_DENOMINATOR")
    result = {}
    for width in (1, 2):
        counts = {str(b): Counter() for b in BUFFERS}
        for receipt, i in zip(boundaries, selected):
            cutoff = commits[i][1] - 3 * M15
            if receipt.cutoff_utc != cutoff:
                raise ValueError("P1146_BOUNDARY_CLOCK_DRIFT")
            snap = pairs[i][0]
            cap, trend = _ordinal_profile(snap, width)
            category = ("NO_CAPACITY" if not cap else
                        "NOT_FRESH" if d1_state(snap, cutoff=cutoff)
                        != "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED" else
                        "MIXED_OR_EQUAL" if trend == "UNKNOWN" else "DIRECTION_PRESENT")
            for b in BUFFERS:
                for _, value in evaluate_private_buffered_invalidation(
                        receipt, buffer=b, mode=mode):
                    counts[str(b)][category, state_name(value)] += 1
        profiles = {}
        for b in BUFFERS:
            c = counts[str(b)]
            if any(sum(c[d, s] for d in _D1) != baseline["profiles"][str(b)][s]
                   for s in _STATES):
                raise ValueError("P1146_BUFFER_DENOMINATOR")
            profiles[str(b)] = {d: {s: c[d, s] for s in _STATES} for d in _D1}
        result[str(width)] = profiles
    return {"schema": "MFX_P1160_BUFFER_D1_JOINT_V1",
            "sampled_setups": len(boundaries), "widths": result,
            "original_context_replaced": False, "parameter_selected": False,
            "source_admission": False, "historical_oos_qualified": False,
            "may_publish_buy_sell": False, "may_trade": False, "action": "NO_SIGNAL"}
