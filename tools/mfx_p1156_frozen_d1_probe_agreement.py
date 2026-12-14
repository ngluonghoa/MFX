"""P1156 isolate H4 observed probe-clock changes with original D1 fixed."""
from collections import Counter

from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from tools.mfx_p940_full_d1_joint import M15, vintage_pairs
from tools.mfx_p1151_ordinal_clock_stability import _direction
from tools.mfx_p1155_frozen_h4_agreement import _agreement, _h4

_STATES = ("UNKNOWN", "ALIGNED", "OPPOSED")


def frozen_d1_probe_agreement(commits, native, history, *, mode=MfxMode.RESEARCH):
    require_candidate_mode(mode)
    pairs = vintage_pairs(commits, history)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    joint = {i for i in census.private_eligible_indices if decisions[i].complete}
    full = {w: Counter() for w in (1, 2)}
    subset = {w: Counter() for w in (1, 2)}
    for i, ((decision, end), (a, _)) in enumerate(zip(commits, pairs)):
        clocks = tuple(end - j * M15 for j in (3, 2, 1))
        dirs = {w: _direction(a, clocks[0], w) for w in (1, 2)}
        h4 = (tuple(_h4(native, c, decision) for c in clocks)
              if any(d != "UNKNOWN" for d in dirs.values()) else ("UNKNOWN",) * 3)
        for w, d in dirs.items():
            key = "_TO_".join(_agreement(d, h) for h in h4)
            full[w][key] += 1
            if i in joint:
                subset[w][key] += 1
    keys = tuple("_TO_".join((a, b, c)) for a in _STATES for b in _STATES for c in _STATES)
    return {"schema": "MFX_P1156_FROZEN_D1_PROBE_AGREEMENT_V1",
            "setups": len(commits), "joint_setups": len(joint),
            "widths": {str(w): {"full": {k: full[w][k] for k in keys},
                                "joint": {k: subset[w][k] for k in keys}} for w in (1, 2)},
            "original_context_replaced": False, "parameter_selected": False,
            "source_admission": False, "historical_oos_qualified": False,
            "may_publish_buy_sell": False, "may_trade": False, "action": "NO_SIGNAL"}
