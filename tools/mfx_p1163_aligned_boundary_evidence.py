"""P1163 private same-setup ordinal D1/H4 agreement and matching-side boundary state."""
from collections import Counter

from mfx_research.p230_private_boundary_path import (
    BUFFERS, evaluate_private_buffered_invalidation, summarize_private_buffer_research,
)
from mfx_research.unified_modes import MfxMode
from tools.mfx_p940_full_d1_joint import M15, d1_state, vintage_pairs
from tools.mfx_p1144_option_b_ordinal_research import _ordinal_profile
from tools.mfx_p1157_buffer_transition import state_name

_STATES = ("INVALIDATED", "INTACT_OBSERVED_GRID", "UNKNOWN")


def aligned_boundary_evidence(boundaries, commits, history, selected, contexts, *,
                              mode=MfxMode.RESEARCH):
    summarize_private_buffer_research(boundaries, mode=mode)
    pairs = vintage_pairs(commits, history)
    if (type(selected) is not tuple or type(contexts) is not tuple
            or not len(selected) == len(contexts) == len(boundaries)
            or any(type(i) is not int or not 0 <= i < len(commits) for i in selected)
            or tuple(sorted(set(selected))) != selected):
        raise ValueError("P1146_BUFFER_DENOMINATOR")
    result = {}
    for width in (1, 2):
        eligible = 0
        matched = {str(b): Counter() for b in BUFFERS}
        other = {str(b): Counter() for b in BUFFERS}
        for boundary, i, context in zip(boundaries, selected, contexts):
            cutoff = commits[i][1] - 3 * M15
            if boundary.cutoff_utc != cutoff or context.cutoff_utc != cutoff:
                raise ValueError("P1146_BOUNDARY_CLOCK_DRIFT")
            if (context.action != "NO_SIGNAL" or context.may_trade
                    or context.may_publish_buy_sell or context.numeric_policy_approved
                    or context.d1_calendar_qualified or context.publisher_first_known_verified):
                raise ValueError("P1144_H4_RESEARCH_AUTHORITY_DRIFT")
            snap = pairs[i][0]
            cap, trend = _ordinal_profile(snap, width)
            if (not cap or d1_state(snap, cutoff=cutoff)
                    != "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED"
                    or trend not in ("UP", "DOWN") or trend != context.h4_trend
                    or context.h4_status != "PRETRIGGER_H4_DRAFT_STRUCTURE_COMPUTED"):
                continue
            eligible += 1
            side = "B2" if trend == "UP" else "S2"
            for b in BUFFERS:
                for rule, value in evaluate_private_buffered_invalidation(
                        boundary, buffer=b, mode=mode):
                    bucket = matched if rule == side else other
                    bucket[str(b)][state_name(value)] += 1
        profiles = {}
        for b in BUFFERS:
            a, z = matched[str(b)], other[str(b)]
            if sum(a.values()) != eligible or sum(z.values()) != eligible:
                raise ValueError("P1146_BUFFER_DENOMINATOR")
            profiles[str(b)] = {"matching": {s: a[s] for s in _STATES},
                                "opposite": {s: z[s] for s in _STATES}}
        result[str(width)] = {"aligned_setups": eligible, "profiles": profiles}
    return {"schema": "MFX_P1163_ALIGNED_BOUNDARY_EVIDENCE_V1",
            "sampled_setups": len(boundaries), "widths": result,
            "direction_released": False, "parameter_selected": False,
            "source_admission": False, "historical_oos_qualified": False,
            "may_publish_buy_sell": False, "may_trade": False, "action": "NO_SIGNAL"}
