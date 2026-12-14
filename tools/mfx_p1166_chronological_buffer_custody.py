"""P1166 fixed descriptive chronological cohorts for actual sampled buffer outcomes."""
from collections import Counter

from mfx_research.p230_private_boundary_path import (
    BUFFERS, evaluate_private_buffered_invalidation, summarize_private_buffer_research,
)
from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, MAX_SAMPLE, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.unified_modes import MfxMode
from tools.mfx_p940_full_d1_joint import M15
from tools.mfx_p1157_buffer_transition import state_name

_STATES = ("INVALIDATED", "INTACT_OBSERVED_GRID", "UNKNOWN")
_COHORTS = ("earlier", "later")


def chronological_buffer_custody(boundaries, commits, selected, *, mode=MfxMode.RESEARCH):
    baseline = summarize_private_buffer_research(boundaries, mode=mode)
    census = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    joint = tuple(i for i in census.private_eligible_indices if decisions[i].complete)
    if selected != joint[-MAX_SAMPLE:] or len(selected) != len(boundaries):
        raise ValueError("P1146_BUFFER_DENOMINATOR")
    blocks = tuple(dict.fromkeys(known for known, _ in commits))
    split = max(1, 2 * len(blocks) // 3) if blocks else 0
    earlier = set(blocks[:split])

    def cohort(i):
        return "earlier" if commits[i][0] in earlier else "later"

    full = Counter(cohort(i) for i in joint)
    sampled = Counter(cohort(i) for i in selected)
    counts = {str(b): Counter() for b in BUFFERS}
    for boundary, i in zip(boundaries, selected):
        if boundary.cutoff_utc != commits[i][1] - 3 * M15:
            raise ValueError("P1146_BOUNDARY_CLOCK_DRIFT")
        key = cohort(i)
        for b in BUFFERS:
            for _, value in evaluate_private_buffered_invalidation(boundary, buffer=b, mode=mode):
                counts[str(b)][key, state_name(value)] += 1
    for b in BUFFERS:
        if (any(sum(counts[str(b)][k, s] for k in _COHORTS)
                != baseline["profiles"][str(b)][s] for s in _STATES)
                or any(sum(counts[str(b)][k, s] for s in _STATES) != 2 * sampled[k]
                       for k in _COHORTS)):
            raise ValueError("P1146_BUFFER_DENOMINATOR")
    return {"schema": "MFX_P1166_CHRONOLOGICAL_BUFFER_CUSTODY_V1",
            "clock_blocks": {"earlier": split, "later": len(blocks) - split},
            "cohorts": {k: {"joint_setups": full[k], "sampled_setups": sampled[k],
                            "excluded_setups": full[k] - sampled[k],
                            "profiles": {str(b): {s: counts[str(b)][k, s] for s in _STATES}
                                         for b in BUFFERS}} for k in _COHORTS},
            "split_selected_for_calibration": False, "independent_samples_inferred": False,
            "historical_oos_qualified": False, "parameter_selected": False,
            "may_trade": False, "may_publish_buy_sell": False, "action": "NO_SIGNAL"}
