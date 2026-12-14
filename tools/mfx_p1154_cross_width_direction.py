"""P1154 paired original-clock D1 ordinal width agreement.

Count paired support, not independent samples, and do not choose a width.
"""
from collections import Counter

from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from tools.mfx_p940_full_d1_joint import M15, vintage_pairs
from tools.mfx_p1151_ordinal_clock_stability import _direction

_STATES = ("NEITHER_DIRECTION", "ONE_ONE_ONLY", "TWO_TWO_ONLY",
           "BOTH_AGREE", "BOTH_DISAGREE")


def _agreement(a, b):
    if a == "UNKNOWN":
        return "NEITHER_DIRECTION" if b == "UNKNOWN" else "TWO_TWO_ONLY"
    if b == "UNKNOWN":
        return "ONE_ONE_ONLY"
    return "BOTH_AGREE" if a == b else "BOTH_DISAGREE"


def cross_width_direction(commits, history, *, mode=MfxMode.RESEARCH):
    require_candidate_mode(mode)
    pairs = vintage_pairs(commits, history)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    joint = {i for i in census.private_eligible_indices if decisions[i].complete}
    full, subset = Counter(), Counter()
    for i, ((_, end), (snap, _)) in enumerate(zip(commits, pairs)):
        cutoff = end - 3 * M15
        state = _agreement(_direction(snap, cutoff, 1), _direction(snap, cutoff, 2))
        full[state] += 1
        if i in joint:
            subset[state] += 1
    return {"schema": "MFX_P1154_PAIRED_WIDTH_DIRECTION_V1",
            "setups": len(commits), "joint_setups": len(joint),
            "full": {s: full[s] for s in _STATES},
            "joint": {s: subset[s] for s in _STATES},
            "width_selected": False, "independent_samples_inferred": False,
            "source_admission": False, "historical_oos_qualified": False,
            "may_publish_buy_sell": False, "may_trade": False, "action": "NO_SIGNAL"}
