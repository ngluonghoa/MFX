"""Offline SIM cross-timeframe price and availability witnesses; no native source admission."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from forex_trading.market_data import MarketBar, Timeframe
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p547_sim_common_event import SimEventPacket
from mfx_research.p557_sim_event_windows import _SPAN, _grid, select_event_window


@dataclass(frozen=True, slots=True)
class SimAggregateWitness:
    child: Timeframe
    target: Timeframe
    start: datetime
    end: datetime
    child_count: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    available_at: datetime
    child_sha256: str
    action: str = "NO_SIGNAL"
    source_admitted: bool = False


def _fold_rows(rows: tuple[MarketBar, ...], target: Timeframe) -> SimAggregateWitness:
    first, last = rows[0], rows[-1]
    return SimAggregateWitness(
        first.key.timeframe, target, first.key.bar_start_utc, last.key.bar_end_utc,
        len(rows), first.open, max(b.high for b in rows), min(b.low for b in rows), last.close,
        max(max(b.first_known_utc, b.observation.retrieved_at_utc) for b in rows),
        _fingerprint(("MFX:SIM:AGGREGATE:CHILDREN:V1", rows)),
    )


def aggregate_m15_event_window(packet: SimEventPacket, target: Timeframe, start: datetime,
                               asof: datetime) -> SimAggregateWitness:
    if type(target) is not Timeframe or target not in (Timeframe.H1, Timeframe.H4, Timeframe.D1):
        raise ValueError("P587_SUPPORTED_TARGET")
    _grid(start, _SPAN[target])
    rows = select_event_window(packet, Timeframe.M15, start, start+_SPAN[target], asof)
    return _fold_rows(rows, target)
