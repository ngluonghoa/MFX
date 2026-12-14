"""P1165 quantify repeated whole D1 vintage exposures in sampled boundary outcomes."""
from collections import Counter, defaultdict

from mfx_research.p230_private_boundary_path import (
    BUFFERS, evaluate_private_buffered_invalidation, summarize_private_buffer_research,
)
from mfx_research.unified_modes import MfxMode
from tools.mfx_p940_full_d1_joint import M15, vintage_pairs
from tools.mfx_p1157_buffer_transition import state_name

_STATES = ("INVALIDATED", "INTACT_OBSERVED_GRID", "UNKNOWN")


def vintage_outcome_concentration(boundaries, commits, history, selected, *,
                                  mode=MfxMode.RESEARCH):
    baseline = summarize_private_buffer_research(boundaries, mode=mode)
    pairs = vintage_pairs(commits, history)
    if (type(selected) is not tuple or len(selected) != len(boundaries)
            or any(type(i) is not int or not 0 <= i < len(commits) for i in selected)
            or tuple(sorted(set(selected))) != selected):
        raise ValueError("P1146_BUFFER_DENOMINATOR")
    grouped = {str(b): defaultdict(Counter) for b in BUFFERS}
    missing = {str(b): Counter() for b in BUFFERS}
    sizes = Counter()
    for boundary, i in zip(boundaries, selected):
        if boundary.cutoff_utc != commits[i][1] - 3 * M15:
            raise ValueError("P1146_BOUNDARY_CLOCK_DRIFT")
        snapshot = pairs[i][0]
        if snapshot is not None:
            sizes[snapshot.identity] += 1
        for b in BUFFERS:
            for _, value in evaluate_private_buffered_invalidation(boundary, buffer=b, mode=mode):
                target = missing[str(b)] if snapshot is None else grouped[str(b)][snapshot.identity]
                target[state_name(value)] += 1
    profiles = {}
    for b in BUFFERS:
        rows = tuple(grouped[str(b)].values())
        absent = missing[str(b)]
        if any(sum(c[s] for c in rows) + absent[s] != baseline["profiles"][str(b)][s]
               for s in _STATES):
            raise ValueError("P1146_BUFFER_DENOMINATOR")
        profiles[str(b)] = {
            s: {"distinct_visible_vintages": sum(c[s] > 0 for c in rows),
                "maximum_side_exposures_in_one_vintage": max((c[s] for c in rows), default=0),
                "no_vintage_side_exposures": absent[s]} for s in _STATES}
    return {"schema": "MFX_P1165_VINTAGE_OUTCOME_CONCENTRATION_V1",
            "sampled_setups": len(boundaries), "visible_vintages": len(sizes),
            "max_setups_per_vintage": max(sizes.values(), default=0),
            "profiles": profiles, "independent_samples_inferred": False,
            "historical_oos_qualified": False, "parameter_selected": False,
            "may_trade": False, "may_publish_buy_sell": False, "action": "NO_SIGNAL"}
