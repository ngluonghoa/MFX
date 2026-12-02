"""Chronological replay from one sealed offline SIM M5 archive; not a market backtest."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from forex_trading.quotes import Quote
from mfx_research.p547_sim_common_event import _validate_event_quote
from mfx_research.p607_sim_m5_source import (
    SimM5Source, SimM5Features, SimM5ProjectionPlan, seal_sim_m5_source, _reference_window,
)
from re import fullmatch


@dataclass(frozen=True, slots=True)
class SimArchiveWindow:
    event_id: str
    projection: SimM5ProjectionPlan
    decision: datetime
    quote: Quote | None = field(default=None,repr=False)

    def __post_init__(self) -> None:
        if type(self.event_id) is not str or fullmatch(r"SIM:[A-Za-z0-9_.:-]{1,124}",self.event_id) is None:
            raise ValueError("P627_EXACT_SIM_EVENT_ID")
        if type(self.projection) is not SimM5ProjectionPlan:
            raise TypeError("P627_EXACT_ARCHIVE_WINDOW")
        if type(self.decision) is not datetime or self.decision.utcoffset() != timedelta(0):
            raise ValueError("P627_UTC_DECISION")
        if self.projection.end > self.decision:
            raise ValueError("P627_UNCLOSED_ARCHIVE_WINDOW")


def _seal_archive(archive: SimM5Source) -> SimM5Features:
    features = seal_sim_m5_source(archive)
    if features.quote is not None:
        raise ValueError("P627_ARCHIVE_QUOTE_NOT_EVENT_QUOTE")
    return features


def _slice_archive(features: SimM5Features, window: SimArchiveWindow) -> SimM5Source:
    if type(window) is not SimArchiveWindow:
        raise TypeError("P627_EXACT_ARCHIVE_WINDOW")
    _validate_event_quote(window.quote,features.provider,window.decision)
    rows = _reference_window(features,window.projection.start,window.projection.end,window.decision)
    return SimM5Source(window.event_id,window.decision,rows,window.quote)


def slice_sim_m5_archive(archive: SimM5Source, window: SimArchiveWindow) -> SimM5Source:
    """Do not pass final archive rows or final quote to an earlier detector event."""
    return _slice_archive(_seal_archive(archive),window)
