"""Causal H4 pivot scarcity attribution on exact private P228 input; NO_SIGNAL."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any

from mfx_cache.native_fx_htf import NativeFXBar
from mfx_research.sealed_multibar_private_features import _number
from mfx_research.shared_pivot_selection import strict_pivot_indices
from mfx_research.six_tf_readonly_context import GRACE, MAX_H4_AGE
from tools.mfx_h4_source_coverage import _native_label
from tools.mfx_p920_full_h4_readiness import pretrigger_structure

H4 = timedelta(hours=4)
M15 = timedelta(minutes=15)
UTC = timezone.utc


@dataclass(frozen=True, slots=True, repr=False)
class PrivatePivotInput:
    setup_index: int
    cutoff: datetime
    decision: datetime
    rows: tuple[tuple[datetime, NativeFXBar], ...] = field(repr=False)
    tail_count: int
    tail_has_gap: bool


def _tail_at(history, cutoff):
    """Exact settled visible P228 last 16, then latest contiguous UTC suffix."""
    raw = tuple((known, bar) for known, bars in history if known <= cutoff
                for bar in bars if _native_label(bar.native_open_label) + H4 <= cutoff - GRACE)[-16:]
    start = len(raw) - 1
    while start > 0:
        if (_native_label(raw[start][1].native_open_label)
                - _native_label(raw[start - 1][1].native_open_label)) != H4:
            break
        start -= 1
    rows = raw[max(0, start):]
    return rows, len(raw), len(rows) != len(raw)


def causal_deficit_inputs(commits, history):
    """Bind actual insufficient-pivot setups to original causal candle identities."""
    states = pretrigger_structure(commits, history)
    if len(states) != len(commits):
        raise ValueError("P950_SETUP_DENOMINATOR")
    result = []
    for i, ((decision, end), state) in enumerate(zip(commits, states)):
        if state != "PIVOTS_INSUFFICIENT":
            continue
        cutoff = end - 3 * M15
        rows, count, gap = _tail_at(history, cutoff)
        if not rows or cutoff - _native_label(rows[-1][1].native_open_label) - H4 > MAX_H4_AGE:
            raise ValueError("P950_FRESH_CAUSAL_INPUT_DRIFT")
        result.append(PrivatePivotInput(i, cutoff, decision, rows, count, gap))
    return tuple(result)
