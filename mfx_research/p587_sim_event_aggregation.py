"""Offline SIM cross-timeframe price and availability witnesses; no native source admission."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from forex_trading.market_data import MarketBar, Timeframe
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p547_sim_common_event import SimEventPacket, compute_sim_event_features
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
    return aggregate_event_window(packet, Timeframe.M15, target, start, asof)


@dataclass(frozen=True, slots=True)
class SimParentComparison:
    witness: SimAggregateWitness = field(repr=False)
    parent_sha256: str | None
    status: str
    action: str = "NO_SIGNAL"
    native_source_verified: bool = False


def _compare_parent(packet: SimEventPacket, witness: SimAggregateWitness,
                     asof: datetime) -> SimParentComparison:
    features = compute_sim_event_features(packet)
    parent = next((b for b in features.bars if b.key.timeframe is witness.target
                   and b.key.bar_start_utc == witness.start), None)
    if parent is None:
        return SimParentComparison(witness, None, "MISSING_PARENT")
    digest = _fingerprint(parent)
    if max(parent.first_known_utc, parent.observation.retrieved_at_utc) > asof:
        return SimParentComparison(witness, digest, "PARENT_NOT_KNOWN_AT_ASOF")
    if (parent.open, parent.high, parent.low, parent.close) != (
            witness.open, witness.high, witness.low, witness.close):
        return SimParentComparison(witness, digest, "PRICE_MISMATCH")
    if parent.first_known_utc < witness.available_at:
        return SimParentComparison(witness, digest, "PARENT_PRECEDES_CHILD_AVAILABILITY")
    return SimParentComparison(witness, digest, "MATCH")


def compare_m15_event_parent(packet: SimEventPacket, target: Timeframe, start: datetime,
                             asof: datetime) -> SimParentComparison:
    return _compare_parent(packet, aggregate_m15_event_window(packet, target, start, asof), asof)


_AGGREGATION_EDGES = frozenset((
    (Timeframe.M15, Timeframe.H1), (Timeframe.M15, Timeframe.H4), (Timeframe.M15, Timeframe.D1),
    (Timeframe.H1, Timeframe.H4), (Timeframe.H1, Timeframe.D1), (Timeframe.H4, Timeframe.D1),
))


def aggregate_event_window(packet: SimEventPacket, child: Timeframe, target: Timeframe,
                           start: datetime, asof: datetime) -> SimAggregateWitness:
    if (type(child) is not Timeframe or type(target) is not Timeframe
            or (child, target) not in _AGGREGATION_EDGES):
        raise ValueError("P589_SUPPORTED_AGGREGATION_EDGE")
    _grid(start, _SPAN[target])
    rows = select_event_window(packet, child, start, start+_SPAN[target], asof)
    return _fold_rows(rows, target)
