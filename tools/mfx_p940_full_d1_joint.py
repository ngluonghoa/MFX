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
