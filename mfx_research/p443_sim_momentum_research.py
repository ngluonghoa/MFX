"""E07 B8/FX-S10 momentum continuation, explicit unapproved SIM research.

No real D1 rights, source numeric approval, signal, or release authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from forex_trading.market_data import MarketBar, Timeframe
from forex_trading.quotes import ensure_utc
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p044_sim_range_rejection import _id, _multiple

VERSION = "MFX_P443_SIM_E07_MOMENTUM_V1"


@dataclass(frozen=True, slots=True)
class MomentumPolicy:
    version: str
    pivot: SyntheticPivotParameters
    context_count: int
    daily_count: int
    base_count: int
    max_m15_bars: int
    base_adr_fraction: Decimal
    near_adr_fraction: Decimal
    min_space_adr_fraction: Decimal

    def __post_init__(self) -> None:
        _id(self.version, "momentum")
        if type(self.pivot) is not SyntheticPivotParameters:
            raise TypeError("P443_EXACT_SIM_PIVOT_POLICY")
        minimum = self.pivot.left_bars + self.pivot.right_bars + 4
        if type(self.context_count) is not int or not minimum <= self.context_count <= 128:
            raise ValueError("P443_EXPLICIT_CONTEXT_COUNT")
        if type(self.daily_count) is not int or not 2 <= self.daily_count <= 64:
            raise ValueError("P443_EXPLICIT_PRIOR_D1_COUNT")
        if type(self.base_count) is not int or not 3 <= self.base_count < self.context_count:
            raise ValueError("P443_EXPLICIT_BASE_COUNT")
        if type(self.max_m15_bars) is not int or not 2 <= self.max_m15_bars <= 96:
            raise ValueError("P443_BOUNDED_SAME_DAY_M15_COUNT")
        for field in ("base_adr_fraction", "near_adr_fraction", "min_space_adr_fraction"):
            _multiple(getattr(self, field), field)


@dataclass(frozen=True, slots=True)
class MomentumBars:
    d1: tuple[MarketBar, ...]
    h4: tuple[MarketBar, ...]
    h1: tuple[MarketBar, ...]
    m15: tuple[MarketBar, ...]
    confirm_h1: tuple[MarketBar, ...]
    confirm_h4: tuple[MarketBar, ...]


def _known_at(bar: MarketBar) -> datetime:
    return max(bar.first_known_utc, bar.observation.retrieved_at_utc)


def _exact_rows(rows: tuple[MarketBar, ...], minimum: int, maximum: int) -> None:
    if (type(rows) is not tuple or not minimum <= len(rows) <= maximum
            or any(type(b) is not MarketBar for b in rows)):
        raise ValueError("P443_EXACT_BOUNDED_SERIES")


def _momentum_cutoff(data: MomentumBars, policy: MomentumPolicy) -> datetime:
    _exact_rows(data.d1, policy.daily_count, policy.daily_count)
    for rows in (data.h4, data.h1):
        _exact_rows(rows, policy.context_count, policy.context_count)
    _exact_rows(data.m15, 1, policy.max_m15_bars)
    _exact_rows(data.confirm_h1, 0, 24)
    _exact_rows(data.confirm_h4, 0, 6)
    cutoff = data.m15[0].key.bar_start_utc
    if any((cutoff.hour, cutoff.minute, cutoff.second, cutoff.microsecond)):
        raise ValueError("P443_EXPLICIT_UTC_DAY_START")
    if any(rows[-1].key.bar_end_utc != cutoff for rows in (data.d1, data.h4, data.h1)):
        raise ValueError("P443_COMMON_PREKNOWN_D1_H4_H1_CUTOFF")
    return cutoff


def _momentum_lineage(prior: tuple[MarketBar, ...], later: tuple[MarketBar, ...],
                      cutoff: datetime) -> None:
    if not later:
        return
    a, b = prior[-1], later[0]
    if (b.key.bar_start_utc != cutoff or a.observation.stream_id != b.observation.stream_id
            or a.key.aggregation_version != b.key.aggregation_version
            or a.first_known_utc > b.first_known_utc):
        raise ValueError("P443_CONFIRM_LINEAGE_MISMATCH")


def validate_momentum_windows(data: MomentumBars, policy: MomentumPolicy,
                              decision_utc: datetime) -> datetime:
    if type(data) is not MomentumBars or type(policy) is not MomentumPolicy:
        raise TypeError("P443_TYPED_MOMENTUM_INPUTS")
    ensure_utc(decision_utc, "decision_utc")
    cutoff = _momentum_cutoff(data, policy)
    first = data.m15[0]
    pair, provider, calendar = (first.key.instrument_version, first.observation.provider_id,
                                first.key.calendar_version)
    if calendar != "SIM:UTC-CLOSED":
        raise ValueError("P443_SIM_UTC_GRID_REQUIRED")
    for rows, tf, asof in ((data.d1, Timeframe.D1, cutoff), (data.h4, Timeframe.H4, cutoff),
                           (data.h1, Timeframe.H1, cutoff), (data.m15, Timeframe.M15, decision_utc),
                           (data.confirm_h1, Timeframe.H1, decision_utc),
                           (data.confirm_h4, Timeframe.H4, decision_utc)):
        if rows:
            _validate_closed_synthetic(rows, tf, asof, pair, provider, calendar)
    _momentum_lineage(data.h1, data.confirm_h1, cutoff)
    _momentum_lineage(data.h4, data.confirm_h4, cutoff)
    return cutoff

@dataclass(frozen=True, slots=True)
class PriorDailyRange:
    count: int
    mean_range: Decimal
    cutoff: datetime


def prior_daily_range(data: MomentumBars, policy: MomentumPolicy, decision_utc: datetime) -> PriorDailyRange:
    cutoff = validate_momentum_windows(data, policy, decision_utc)
    mean = sum((b.high-b.low for b in data.d1), Decimal(0))/Decimal(policy.daily_count)
    if mean <= 0:
        raise ValueError("P444_POSITIVE_PRIOR_SIM_ADR")
    return PriorDailyRange(policy.daily_count, mean, cutoff)


@dataclass(frozen=True, slots=True)
class MomentumBase:
    timeframe: Timeframe
    upper: Decimal
    lower: Decimal
    width: Decimal


def _momentum_base(rows: tuple[MarketBar, ...], policy: MomentumPolicy,
                   adr: PriorDailyRange) -> MomentumBase | None:
    base = rows[-policy.base_count:]
    upper, lower = max(b.high for b in base), min(b.low for b in base)
    width = upper-lower
    if not 0 < width <= adr.mean_range*policy.base_adr_fraction:
        return None
    return MomentumBase(rows[0].key.timeframe, upper, lower, width)


def observe_momentum_bases(data: MomentumBars, policy: MomentumPolicy,
                            decision_utc: datetime) -> tuple[MomentumBase | None, MomentumBase | None]:
    adr = prior_daily_range(data, policy, decision_utc)
    return _momentum_base(data.h4, policy, adr), _momentum_base(data.h1, policy, adr)
