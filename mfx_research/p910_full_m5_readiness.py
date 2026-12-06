"""Full rooted archive readiness; reuse pinned research, never authorize signals."""
from __future__ import annotations

from datetime import datetime
from typing import Any
from mfx_research.p232_delayed_middle_pairs import (
    MAX_HOURS, MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
    summarize_decision_clocks,
)


def clock_cohorts(commits: tuple[tuple[datetime, datetime], ...]) -> dict[str, Any]:
    """Compare the same suffix against its former bounded raw universe."""
    full = middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    decisions = decision_clock_coverage(commits, max_hours=MAX_FULL_HOURS)
    tail = middle_pair_clock_census(commits[-MAX_HOURS:])
    tail_decisions = decision_clock_coverage(commits[-MAX_HOURS:])
    offset = len(commits)-tail.verified_hours
    full_indices = set(full.private_eligible_indices)
    tail_indices = {offset+i for i in tail.private_eligible_indices}
    if (not tail_indices <= full_indices or decisions[offset:] != tail_decisions):
        raise ValueError("P912_SAME_SUFFIX_RECONCILIATION_FAILED")
    return {
        "full": summarize_decision_clocks(decisions, full),
        "legacy_tail": summarize_decision_clocks(tail_decisions, tail),
        "older_hours_outside_legacy_tail": offset,
        "same_suffix_precursor_contexts_recovered": len(
            {i for i in full_indices if i >= offset}-tail_indices),
        "older_precursor_contexts": sum(i < offset for i in full_indices),
        "same_suffix_decision_grid_equal": True,
    }
