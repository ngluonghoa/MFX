"""Rooted D1/H4/M5 availability research; no canonical source authority."""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from mfx_research.p232_delayed_middle_pairs import (
    MAX_FULL_HOURS, middle_pair_clock_census, decision_clock_coverage,
)
from mfx_research.p254_d1_research_vintage import select_private_d1_research_vintage
from mfx_research.p278_d1_vintage_research import _prices, _capacity
from mfx_research.six_tf_readonly_context import MAX_D1_SESSION_DATE_AGE
from tools.audit_mfx_p209_d1_private_cache import PrivateSnapshot

M15 = timedelta(minutes=15)
UTC = timezone.utc


def vintage_pairs(commits, history):
    """P254 exact whole-snapshot selection at original clocks, never stitched."""
    middle_pair_clock_census(commits, max_hours=MAX_FULL_HOURS)
    if commits:
        select_private_d1_research_vintage(history, cutoff=commits[-1][0])
    for _, snap in history:
        _prices(snap)
    return tuple((select_private_d1_research_vintage(history, cutoff=end - 3 * M15),
                  select_private_d1_research_vintage(history, cutoff=decision))
                 for decision, end in commits)


def d1_state(snap: PrivateSnapshot | None, *, cutoff: datetime) -> str:
    """Exactly P228 civil-date proxy; a visible vintage is not a qualified D1."""
    if snap is None:
        return "NO_ARCHIVE"
    _prices(snap)
    today = cutoff.astimezone(ZoneInfo("Australia/Sydney")).date()
    age = (today - date.fromisoformat(snap.rows[-1].native_open_label)).days
    if not 1 <= age <= MAX_D1_SESSION_DATE_AGE:
        return "STALE"
    if len(snap.rows) < 5:
        return "HISTORY_INSUFFICIENT"
    return "VINTAGE_PRESENT_CALENDAR_UNQUALIFIED"


def setup_d1_states(commits, history):
    pairs = vintage_pairs(commits, history)
    return tuple(d1_state(a, cutoff=end - 3 * M15)
                 for (_, end), (a, _) in zip(commits, pairs))


def setup_calendar_exposure(commits, history) -> dict[str, int | bool]:
    """Reuse P898 calendar census for each original selected whole vintage."""
    from tools.mfx_p890_d1_live_evidence import calendar_coverage
    pairs = vintage_pairs(commits, history)
    result = dict.fromkeys(("visible_setups", "distinct_vintages", "row_exposures",
                            "missing_civil_date_exposures", "missing_weekday_exposures",
                            "setups_with_civil_gaps"), 0)
    seen = set()
    for (decision, _), (snap, _) in zip(commits, pairs):
        if snap is None:
            continue
        counts = calendar_coverage(((decision, snap),))
        result["visible_setups"] += 1
        result["row_exposures"] += counts["observed_rows"]
        result["missing_civil_date_exposures"] += counts["missing_civil_dates"]
        result["missing_weekday_exposures"] += counts["missing_weekday_dates"]
        result["setups_with_civil_gaps"] += int(counts["missing_civil_dates"] > 0)
        seen.add(snap.identity)
    result["distinct_vintages"] = len(seen)
    return {**result, "market_session_calendar_verified": False,
            "weekend_gap_waiver_selected": False}


def setup_capacity_exposure(commits, history) -> dict[str, int | bool]:
    """P278 ordinal capacity weighted by original setups, not directional decisions."""
    result = dict.fromkeys(("visible_setups", "one_one_full", "one_one_without_terminal",
                            "one_one_lost", "two_two_full", "two_two_without_terminal",
                            "two_two_lost"), 0)
    for selected, _ in vintage_pairs(commits, history):
        if selected is None:
            continue
        result["visible_setups"] += 1
        prices = _prices(selected)
        for width, name in ((1, "one_one"), (2, "two_two")):
            before = _capacity(prices, width)
            after = _capacity(prices[:-1], width)
            result[name + "_full"] += int(before)
            result[name + "_without_terminal"] += int(after)
            result[name + "_lost"] += int(before and not after)
    return {**result, "terminal_exclusion_policy_selected": False,
            "d1_trend_qualified": False}


def decision_transitions(commits, history) -> dict[str, Any]:
    """Compare real setup and decision clocks without replacing frozen context."""
    counts: Counter[str] = Counter()
    for (decision, end), (a, b) in zip(commits, vintage_pairs(commits, history)):
        if a is not None and (b is None or b.observed < a.observed):
            raise ValueError("P944_ACTIVE_VINTAGE_REGRESSION")
        kind = ("no_archive" if b is None else "newly_visible" if a is None else
                "same_vintage" if a == b else "new_vintage")
        counts["|".join((d1_state(a, cutoff=end - 3 * M15),
                         d1_state(b, cutoff=decision), kind))] += 1
    if sum(counts.values()) != len(commits):
        raise ValueError("P944_TRANSITION_DENOMINATOR")
    return {"setups": len(commits), "transitions": dict(sorted(counts.items())),
            "frozen_setup_replaced": False}


def setup_decision_revision_exposure(commits, history) -> dict[str, int]:
    """Distinguish terminal/older edits and membership changes, per setup."""
    result = dict.fromkeys(("paired_setups", "changed_vintage_setups", "overlap_rows",
                            "changed_rows", "terminal_changed_rows", "older_changed_rows",
                            "added_rows", "removed_rows"), 0)
    for a, b in vintage_pairs(commits, history):
        if a is None or b is None:
            continue
        result["paired_setups"] += 1
        result["changed_vintage_setups"] += int(a != b)
        before = {row.native_open_label: row.sha256() for row in a.rows}
        after = {row.native_open_label: row.sha256() for row in b.rows}
        terminal = a.rows[-1].native_open_label
        common = before.keys() & after.keys()
        changed = {label for label in common if before[label] != after[label]}
        result["overlap_rows"] += len(common)
        result["changed_rows"] += len(changed)
        result["terminal_changed_rows"] += int(terminal in changed)
        result["older_changed_rows"] += len(changed - {terminal})
        result["added_rows"] += len(after.keys() - before.keys())
        result["removed_rows"] += len(before.keys() - after.keys())
    if (result["terminal_changed_rows"] + result["older_changed_rows"] != result["changed_rows"]
            or result["changed_rows"] > result["overlap_rows"]):
        raise ValueError("P945_REVISION_PARTITION")
    return result


def probe_d1_transitions(commits, history) -> dict[str, Any]:
    """Use actual probe-clock availability, never reassign the original setup."""
    pairs = vintage_pairs(commits, history)
    states: Counter[str] = Counter()
    first_changed = second_changed = later_changed = 0
    for (_, end), (original, decision) in zip(commits, pairs):
        cutoff = end - 3 * M15
        first_clock, second_clock = end - 2 * M15, end - M15
        first = select_private_d1_research_vintage(history, cutoff=first_clock)
        second = select_private_d1_research_vintage(history, cutoff=second_clock)
        observed = [s.observed for s in (original, first, second, decision) if s is not None]
        if observed != sorted(observed):
            raise ValueError("P946_VINTAGE_ORDER")
        states["|".join((d1_state(original, cutoff=cutoff),
                         d1_state(first, cutoff=first_clock),
                         d1_state(second, cutoff=second_clock)))] += 1
        first_changed += int(first != original)
        second_changed += int(second != first)
        later_changed += int(decision != second)
    if sum(states.values()) != len(commits):
        raise ValueError("P946_PROBE_DENOMINATOR")
    return {"setups": len(commits), "state_transitions": dict(sorted(states.items())),
            "first_probe_vintage_changes": first_changed,
            "second_probe_vintage_changes": second_changed,
            "later_before_decision_changes": later_changed,
            "original_context_replaced": False}
