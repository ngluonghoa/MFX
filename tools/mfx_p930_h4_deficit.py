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


def anchor_rows(commits, history):
    """Retain private anchors, with due-grid distance and actual age, not a session SLA."""
    due = expected_slot_states(commits, history)
    native = native_visibility(history)
    rows = []
    for (_, end), (expected, _, _) in zip(commits, due):
        cutoff = end - 3 * M15
        visible = [start for start, known in native.items()
                   if known <= cutoff and start <= expected]
        anchor = max(visible, default=None)
        if anchor is None:
            rows.append((None, None, None))
            continue
        distance = expected - anchor
        if distance < timedelta(0) or distance % H4:
            raise ValueError("P932_ANCHOR_GRID")
        age = cutoff - anchor - H4
        if age < GRACE:
            raise ValueError("P932_ANCHOR_BEFORE_SETTLEMENT")
        rows.append((anchor, distance // H4, age // timedelta(seconds=1)))
    return tuple(rows)


def anchor_age_summary(commits, history) -> dict[str, int]:
    rows = anchor_rows(commits, history)
    present = [(gap, age) for anchor, gap, age in rows if anchor is not None]
    return {"no_anchor": len(rows) - len(present),
            "anchors_with_due_gap": sum(gap > 0 for gap, _ in present),
            "total_due_gap_slots": sum(gap for gap, _ in present),
            "max_due_gap_slots": max((gap for gap, _ in present), default=0),
            "max_anchor_age_seconds": max((age for _, age in present), default=0)}


def pivot_input_deficit(commits, history) -> dict[str, int]:
    """Describe exact P228 input shape only for its insufficient-pivot cohort."""
    from tools.mfx_h4_source_coverage import _native_label
    states = pretrigger_structure(commits, history)
    result = dict.fromkeys(("tail_has_gap", "short_contiguous_history",
                            "full_contiguous_input"), 0)
    for (_, end), state in zip(commits, states):
        if state != "PIVOTS_INSUFFICIENT":
            continue
        cutoff = end - 3 * M15
        starts = tuple(_native_label(b.native_open_label)
                       for known, bars in history if known <= cutoff
                       for b in bars if _native_label(b.native_open_label) + H4 <= cutoff - GRACE)[-16:]
        if not starts:
            raise ValueError("P933_PIVOT_INPUT_MISSING")
        if any(b - a != H4 for a, b in zip(starts, starts[1:])):
            result["tail_has_gap"] += 1
        elif len(starts) < 16:
            result["short_contiguous_history"] += 1
        else:
            result["full_contiguous_input"] += 1
    if sum(result.values()) != states.count("PIVOTS_INSUFFICIENT"):
        raise ValueError("P933_PIVOT_PARTITION")
    return result
