"""P1164 observed archive-availability delay and exact boundary outcomes."""
from collections import Counter
from datetime import timedelta

from mfx_research.p230_private_boundary_path import (
    BUFFERS, evaluate_private_buffered_invalidation, summarize_private_buffer_research,
)
from mfx_research.p232_delayed_middle_pairs import MAX_FULL_HOURS, middle_pair_clock_census
from mfx_research.unified_modes import MfxMode
from tools.mfx_p940_full_d1_joint import M15
from tools.mfx_p1157_buffer_transition import state_name

_BINS = ("LT_15_MIN", "15_TO_LT_60_MIN", "60_TO_LT_240_MIN", "GE_240_MIN")
_STATES = ("INVALIDATED", "INTACT_OBSERVED_GRID", "UNKNOWN")


def _lag_bin(delay):
    for i, minutes in enumerate((15, 60, 240)):
        if delay < timedelta(minutes=minutes):
            return _BINS[i]
    return _BINS[-1]


def archive_lag_outcomes(boundaries, commits, selected, *, mode=MfxMode.RESEARCH):
    baseline = summarize_private_buffer_research(boundaries, mode=mode)
    middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    if (type(selected) is not tuple or len(selected) != len(boundaries)
            or any(type(i) is not int or not 0 <= i < len(commits) for i in selected)
            or tuple(sorted(set(selected))) != selected):
        raise ValueError("P1146_BUFFER_DENOMINATOR")
    counts = {str(b): Counter() for b in BUFFERS}
    setups = Counter()
    for boundary, i in zip(boundaries, selected):
        known, end = commits[i]
        if boundary.cutoff_utc != end - 3 * M15:
            raise ValueError("P1146_BOUNDARY_CLOCK_DRIFT")
        key = _lag_bin(known - end)
        setups[key] += 1
        for b in BUFFERS:
            for _, value in evaluate_private_buffered_invalidation(boundary, buffer=b, mode=mode):
                counts[str(b)][key, state_name(value)] += 1
    for b in BUFFERS:
        if any(sum(counts[str(b)][k, s] for k in _BINS)
               != baseline["profiles"][str(b)][s] for s in _STATES):
            raise ValueError("P1146_BUFFER_DENOMINATOR")
    return {"schema": "MFX_P1164_ARCHIVE_LAG_OUTCOMES_V1",
            "sampled_setups": len(boundaries), "lag_setups": {k: setups[k] for k in _BINS},
            "profiles": {str(b): {k: {s: counts[str(b)][k, s] for s in _STATES}
                                   for k in _BINS} for b in BUFFERS},
            "publisher_first_known_verified": False, "lag_policy_selected": False,
            "historical_oos_qualified": False, "may_trade": False,
            "may_publish_buy_sell": False, "action": "NO_SIGNAL"}
