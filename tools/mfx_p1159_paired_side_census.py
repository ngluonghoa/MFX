"""P1159 count unordered paired side states, preserving setup denominator."""
from collections import Counter

from mfx_research.p230_private_boundary_path import (
    BUFFERS, evaluate_private_buffered_invalidation, summarize_private_buffer_research,
)
from mfx_research.unified_modes import MfxMode
from tools.mfx_p1157_buffer_transition import state_name

_STATES = ("INVALIDATED", "INTACT_OBSERVED_GRID", "UNKNOWN")


def paired_side_census(boundaries, *, mode=MfxMode.RESEARCH):
    baseline = summarize_private_buffer_research(boundaries, mode=mode)
    keys = tuple((a, b) for i, a in enumerate(_STATES) for b in _STATES[i:])
    result = {}
    for buffer in BUFFERS:
        counts = Counter()
        for row in boundaries:
            states = [state_name(v) for _, v in evaluate_private_buffered_invalidation(
                row, buffer=buffer, mode=mode)]
            counts[tuple(sorted(states, key=_STATES.index))] += 1
        expected = baseline["profiles"][str(buffer)]
        if (sum(counts.values()) != len(boundaries)
                or any(sum(pair.count(s) * n for pair, n in counts.items()) != expected[s]
                       for s in _STATES)):
            raise ValueError("P1145_RESEARCH_DENOMINATOR")
        result[str(buffer)] = {"_AND_".join(k): counts[k] for k in keys}
    return {"schema": "MFX_P1159_PAIRED_SIDE_CENSUS_V1",
            "setups": len(boundaries), "profiles": result,
            "direction_released": False, "parameter_selected": False,
            "independent_samples_inferred": False, "historical_oos_qualified": False,
            "may_trade": False, "may_publish_buy_sell": False, "action": "NO_SIGNAL"}
