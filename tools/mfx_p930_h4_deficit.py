"""Full-rooted H4 deficit attribution; private clock research only."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from typing import Any

from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.six_tf_readonly_context import _expected_last_closed, GRACE
from tools.mfx_p920_full_h4_readiness import native_visibility, pretrigger_structure

HOUR = timedelta(hours=1)
H4 = 4 * HOUR
M15 = timedelta(minutes=15)
UTC = timezone.utc


def expected_slot_states(commits, history):
    """At original cutoff distinguish exact due native slot missing from late."""
    middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    native = native_visibility(history)
    result = []
    for _, end in commits:
        cutoff = end - 3 * M15
        start = _expected_last_closed(cutoff, 240) - H4
        known = native.get(start)
        state = "ABSENT" if known is None else "VISIBLE" if known <= cutoff else "LATE"
        result.append((start, known, state))
    return tuple(result)


def late_due_partition(commits, history) -> dict[str, int]:
    """Late observations are never promoted to the original setup."""
    result = dict.fromkeys(("first_probe", "second_probe", "by_decision", "after_decision"), 0)
    rows = expected_slot_states(commits, history)
    for (decision, end), (_, known, state) in zip(commits, rows):
        if state != "LATE":
            continue
        if known is None or known <= end - 3 * M15:
            raise ValueError("P931_LATE_CLOCK_DRIFT")
        key = ("first_probe" if known <= end - 2 * M15 else
               "second_probe" if known <= end - M15 else
               "by_decision" if known <= decision else "after_decision")
        result[key] += 1
    if sum(result.values()) != sum(row[2] == "LATE" for row in rows):
        raise ValueError("P931_LATE_PARTITION")
    return result
