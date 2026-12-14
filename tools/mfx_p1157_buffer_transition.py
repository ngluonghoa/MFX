"""P1157 paired buffer transitions on identical audited side receipts."""
from collections import Counter

from mfx_research.p230_private_boundary_path import (
    BUFFERS, evaluate_private_buffered_invalidation, summarize_private_buffer_research,
)
from mfx_research.unified_modes import MfxMode

_STATES = ("INVALIDATED", "INTACT_OBSERVED_GRID", "UNKNOWN")


def state_name(value):
    return "INVALIDATED" if value is True else "INTACT_OBSERVED_GRID" if value is False else "UNKNOWN"


def buffer_transitions(boundaries, *, mode=MfxMode.RESEARCH):
    baseline = summarize_private_buffer_research(boundaries, mode=mode)
    counts = [Counter() for _ in range(len(BUFFERS) - 1)]
    for receipt in boundaries:
        profiles = [tuple(state_name(v) for _, v in evaluate_private_buffered_invalidation(
            receipt, buffer=b, mode=mode)) for b in BUFFERS]
        for i, (a, b) in enumerate(zip(profiles, profiles[1:])):
            counts[i].update(x + "_TO_" + y for x, y in zip(a, b))
    result = {}
    for i, (a, b) in enumerate(zip(BUFFERS, BUFFERS[1:])):
        table = {x + "_TO_" + y: counts[i][x + "_TO_" + y]
                 for x in _STATES for y in _STATES}
        for x in _STATES:
            if (sum(table[x + "_TO_" + y] for y in _STATES) != baseline["profiles"][str(a)][x]
                    or sum(table[y + "_TO_" + x] for y in _STATES) != baseline["profiles"][str(b)][x]):
                raise ValueError("P1145_RESEARCH_DENOMINATOR")
        result[str(a) + "_TO_" + str(b)] = table
    return {"schema": "MFX_P1157_BUFFER_TRANSITIONS_V1",
            "setups": len(boundaries), "sides_per_transition": 2 * len(boundaries),
            "transitions": result, "parameter_selected": False,
            "independent_samples_inferred": False, "historical_oos_qualified": False,
            "may_publish_buy_sell": False, "may_trade": False, "action": "NO_SIGNAL"}
