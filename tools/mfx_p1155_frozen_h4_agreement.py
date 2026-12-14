"""P1155 isolate D1 revision effect with original H4 context held fixed."""
from collections import Counter

from mfx_research.p228_pretrigger_native import calculate_pretrigger_native
from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from tools.mfx_p940_full_d1_joint import M15, vintage_pairs
from tools.mfx_p1151_ordinal_clock_stability import _direction

_STATES = ("UNKNOWN", "ALIGNED", "OPPOSED")


def _h4(native, cutoff, decision):
    visible = tuple((known, bars) for known, bars in native if known <= cutoff)
    r = calculate_pretrigger_native(visible, (), cutoff=cutoff, decision=decision)
    if (r.cutoff_utc != cutoff or r.action != "NO_SIGNAL" or r.may_trade
            or r.may_publish_buy_sell or r.numeric_policy_approved
            or r.d1_calendar_qualified or r.publisher_first_known_verified
            or r.h4_trend not in ("UP", "DOWN", "UNKNOWN")
            or (r.h4_trend != "UNKNOWN"
                and r.h4_status != "PRETRIGGER_H4_DRAFT_STRUCTURE_COMPUTED")):
        raise ValueError("P1144_H4_RESEARCH_AUTHORITY_DRIFT")
    return r.h4_trend


def _agreement(d1, h4):
    if "UNKNOWN" in (d1, h4):
        return "UNKNOWN"
    return "ALIGNED" if d1 == h4 else "OPPOSED"


def frozen_h4_agreement(commits, native, history, *, mode=MfxMode.RESEARCH):
    require_candidate_mode(mode)
    pairs = vintage_pairs(commits, history)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    joint = {i for i in census.private_eligible_indices if decisions[i].complete}
    full = {w: Counter() for w in (1, 2)}
    subset = {w: Counter() for w in (1, 2)}
    for i, ((decision, end), (a, b)) in enumerate(zip(commits, pairs)):
        cutoff = end - 3 * M15
        dirs = {w: (_direction(a, cutoff, w), _direction(b, decision, w)) for w in (1, 2)}
        h4 = (_h4(native, cutoff, decision)
              if any(d != "UNKNOWN" for pair in dirs.values() for d in pair) else "UNKNOWN")
        for w, (before, after) in dirs.items():
            key = _agreement(before, h4) + "_TO_" + _agreement(after, h4)
            full[w][key] += 1
            if i in joint:
                subset[w][key] += 1
    keys = tuple(a + "_TO_" + b for a in _STATES for b in _STATES)
    return {"schema": "MFX_P1155_FROZEN_H4_AGREEMENT_V1",
            "setups": len(commits), "joint_setups": len(joint),
            "widths": {str(w): {"full": {k: full[w][k] for k in keys},
                                "joint": {k: subset[w][k] for k in keys}} for w in (1, 2)},
            "original_context_replaced": False, "parameter_selected": False,
            "source_admission": False, "historical_oos_qualified": False,
            "may_publish_buy_sell": False, "may_trade": False, "action": "NO_SIGNAL"}
