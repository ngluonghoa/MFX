"""E06 B6/FX-S9 compression research, explicit unapproved SIM hypotheses.

Original early-phase asymmetry is retained; no numeric approval or signal authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from forex_trading.market_data import MarketBar, Timeframe
from forex_trading.quotes import ensure_utc
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.shared_pivot_selection import strict_pivot_indices
from mfx_research.shared_pivot_trend import trend_from_pivot_prices
from mfx_research.p044_sim_range_rejection import _id

VERSION = "MFX_P429_SIM_E06_COMPRESSION_V1"


def _fraction(value: Decimal, field: str) -> None:
    if type(value) is not Decimal or not value.is_finite() or not 0 < value < 1:
        raise ValueError("P429_EXPLICIT_SIM_FRACTION:" + field)


@dataclass(frozen=True, slots=True)
class CompressionPolicy:
    version: str
    pivot: SyntheticPivotParameters
    trend_count: int
    compression_count: int
    max_trigger_bars: int
    max_width_fraction: Decimal
    near_fraction: Decimal

    def __post_init__(self) -> None:
        _id(self.version, "compression")
        if type(self.pivot) is not SyntheticPivotParameters:
            raise TypeError("P429_EXACT_PIVOT_POLICY")
        minimum = self.pivot.left_bars + self.pivot.right_bars + 4
        for count in (self.trend_count, self.compression_count):
            if type(count) is not int or not minimum <= count <= 64:
                raise ValueError("P429_EXPLICIT_CONTEXT_COUNTS")
        if type(self.max_trigger_bars) is not int or not 2 <= self.max_trigger_bars <= 128:
            raise ValueError("P429_EXPLICIT_TRIGGER_COUNT")
        _fraction(self.max_width_fraction, "width")
        _fraction(self.near_fraction, "near")


@dataclass(frozen=True, slots=True)
class CompressionBars:
    h4: tuple[MarketBar, ...]
    h1: tuple[MarketBar, ...]
    m15: tuple[MarketBar, ...]
    confirm_h1: tuple[MarketBar, ...]
    confirm_h4: tuple[MarketBar, ...]


def _known_at(bar: MarketBar) -> datetime:
    return max(bar.first_known_utc, bar.observation.retrieved_at_utc)


def _bounded_rows(rows: tuple[MarketBar, ...], minimum: int, maximum: int) -> None:
    if (type(rows) is not tuple or not minimum <= len(rows) <= maximum
            or any(type(b) is not MarketBar for b in rows)):
        raise ValueError("P429_EXACT_BOUNDED_SERIES")


def _compression_cutoff(data: CompressionBars, policy: CompressionPolicy) -> datetime:
    length = policy.trend_count + policy.compression_count
    for rows in (data.h4, data.h1):
        _bounded_rows(rows, length, length)
    _bounded_rows(data.m15, 1, policy.max_trigger_bars)
    for rows in (data.confirm_h1, data.confirm_h4):
        _bounded_rows(rows, 0, policy.max_trigger_bars)
    cutoff = data.m15[0].key.bar_start_utc
    if any(rows[-1].key.bar_end_utc != cutoff for rows in (data.h4, data.h1)):
        raise ValueError("P429_COMMON_PREKNOWN_CONTEXT_CUTOFF")
    return cutoff


def validate_compression_windows(data: CompressionBars, policy: CompressionPolicy,
                                 decision_utc: datetime) -> datetime:
    if type(data) is not CompressionBars or type(policy) is not CompressionPolicy:
        raise TypeError("P429_TYPED_COMPRESSION_INPUTS")
    ensure_utc(decision_utc, "decision_utc")
    cutoff = _compression_cutoff(data, policy)
    first = data.m15[0]
    pair, provider, calendar = (first.key.instrument_version, first.observation.provider_id,
                                first.key.calendar_version)
    if calendar != "SIM:UTC-CLOSED":
        raise ValueError("P429_SIM_UTC_GRID_REQUIRED")
    for rows, tf, asof in ((data.h4, Timeframe.H4, cutoff), (data.h1, Timeframe.H1, cutoff),
                           (data.m15, Timeframe.M15, decision_utc),
                           (data.confirm_h1, Timeframe.H1, decision_utc),
                           (data.confirm_h4, Timeframe.H4, decision_utc)):
        if rows:
            _validate_closed_synthetic(rows, tf, asof, pair, provider, calendar)
    for rows in (data.confirm_h1, data.confirm_h4):
        if rows and rows[0].key.bar_start_utc != cutoff:
            raise ValueError("P429_CONFIRM_CONTIGUOUS_FROM_CUTOFF")
    return cutoff

def _require_continuing_lineage(prior: tuple[MarketBar, ...],
                                later: tuple[MarketBar, ...]) -> None:
    if not later:
        return
    a, b = prior[-1], later[0]
    if (a.observation.stream_id != b.observation.stream_id
            or a.key.aggregation_version != b.key.aggregation_version
            or a.first_known_utc > b.first_known_utc):
        raise ValueError("P430_CONFIRMATION_LINEAGE_MISMATCH")


def validate_compression_lineage(data: CompressionBars, policy: CompressionPolicy,
                                 decision_utc: datetime) -> datetime:
    cutoff = validate_compression_windows(data, policy, decision_utc)
    _require_continuing_lineage(data.h1, data.confirm_h1)
    _require_continuing_lineage(data.h4, data.confirm_h4)
    return cutoff

@dataclass(frozen=True, slots=True)
class CompressionPivot:
    kind: str
    price: Decimal
    end_utc: datetime
    known_at: datetime


def _known_pivots(rows: tuple[MarketBar, ...], policy: SyntheticPivotParameters,
                   cutoff: datetime) -> tuple[CompressionPivot, ...]:
    prices = tuple((b.high, b.low) for b in rows)
    output = []
    for i, kind in strict_pivot_indices(prices, policy.left_bars, policy.right_bars):
        local = rows[i-policy.left_bars:i+policy.right_bars+1]
        known = max(_known_at(b) for b in local)
        if known <= cutoff:
            bar = rows[i]
            price = bar.high if kind == "HIGH" else bar.low
            output.append(CompressionPivot(kind, price, bar.key.bar_end_utc, known))
    return tuple(output)


@dataclass(frozen=True, slots=True)
class CompressionTrend:
    timeframe: Timeframe
    direction: str
    pivots: tuple[CompressionPivot, ...]


def _trend_before_compression(rows: tuple[MarketBar, ...],
                               policy: CompressionPolicy) -> CompressionTrend:
    boundary = rows[policy.trend_count].key.bar_start_utc
    pivots = _known_pivots(rows[:policy.trend_count], policy.pivot, boundary)
    highs = tuple(p.price for p in pivots if p.kind == "HIGH")
    lows = tuple(p.price for p in pivots if p.kind == "LOW")
    return CompressionTrend(rows[0].key.timeframe, trend_from_pivot_prices(highs, lows), pivots)


def observe_compression_trends(data: CompressionBars, policy: CompressionPolicy,
                                decision_utc: datetime) -> tuple[CompressionTrend, CompressionTrend]:
    validate_compression_lineage(data, policy, decision_utc)
    return (_trend_before_compression(data.h4, policy), _trend_before_compression(data.h1, policy))
