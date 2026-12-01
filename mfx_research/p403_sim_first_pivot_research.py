"""B4/S5 first pullback pivot after a structural reversal: SIM only.

Explicit unapproved research hypotheses, not original numerical parity.
No provider, cache, trade, release or publication authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from forex_trading.market_data import MarketBar, Timeframe
from forex_trading.quotes import ensure_utc
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p044_sim_range_rejection import _id

from mfx_research.shared_pivot_selection import strict_pivot_indices

VERSION = "MFX_P403_SIM_FIRST_HL_LH_AFTER_REVERSAL_V1"


@dataclass(frozen=True, slots=True)
class FirstPivotPolicy:
    version: str
    structural: SyntheticPivotParameters
    pullback: SyntheticPivotParameters

    def __post_init__(self) -> None:
        _id(self.version, "first_pivot_policy")
        if (type(self.structural) is not SyntheticPivotParameters
                or type(self.pullback) is not SyntheticPivotParameters):
            raise TypeError("P403_EXACT_SIM_PIVOT_POLICIES")


@dataclass(frozen=True, slots=True)
class FirstPivotBars:
    four_hour: tuple[MarketBar, ...]
    hourly: tuple[MarketBar, ...]
    pullback_m15: tuple[MarketBar, ...]


def _validate_windows(data: FirstPivotBars, policy: FirstPivotPolicy,
                      decision_utc: datetime) -> datetime:
    if type(data) is not FirstPivotBars or type(policy) is not FirstPivotPolicy:
        raise TypeError("P403_EXACT_RESEARCH_INPUTS")
    ensure_utc(decision_utc, "decision_utc")
    for bars, p in ((data.four_hour, policy.structural), (data.hourly, policy.structural),
                    (data.pullback_m15, policy.pullback)):
        if (type(bars) is not tuple or not p.left_bars + p.right_bars + 2 <= len(bars) <= 128
                or any(type(b) is not MarketBar for b in bars)):
            raise ValueError("P403_BOUNDED_COMPLETE_WINDOWS")
    first = data.pullback_m15[0]
    cutoff = first.key.bar_start_utc
    pair, provider, calendar = (first.key.instrument_version, first.observation.provider_id,
                                first.key.calendar_version)
    if calendar != "SIM:UTC-CLOSED":
        raise ValueError("P403_SIM_UTC_CLOSED_REQUIRED")
    for bars, tf, asof in ((data.four_hour, Timeframe.H4, cutoff),
                           (data.hourly, Timeframe.H1, cutoff),
                           (data.pullback_m15, Timeframe.M15, decision_utc)):
        _validate_closed_synthetic(bars, tf, asof, pair, provider, calendar)
    if (data.hourly[-1].key.bar_end_utc != cutoff
            or not timedelta(0) <= cutoff - data.four_hour[-1].key.bar_end_utc < timedelta(hours=4)):
        raise ValueError("P403_PREKNOWN_CURRENT_STRUCTURAL_CONTEXT")
    return cutoff


@dataclass(frozen=True, slots=True)
class PivotWitness:
    kind: str
    index: int
    price: Decimal
    candidate_end: datetime
    known_at: datetime


def _prefix_pivots(bars: tuple[MarketBar, ...],
                   policy: SyntheticPivotParameters) -> tuple[PivotWitness, ...]:
    prices = tuple((bar.high, bar.low) for bar in bars)
    result = []
    for i, kind in strict_pivot_indices(prices, policy.left_bars, policy.right_bars):
        candidate = bars[i]
        local = bars[i-policy.left_bars:i+policy.right_bars+1]
        known = max(max(b.first_known_utc, b.observation.retrieved_at_utc) for b in local)
        result.append(PivotWitness(kind, i, candidate.high if kind == "HIGH" else candidate.low,
                                   candidate.key.bar_end_utc, known))
    return tuple(result)


def preknown_structure_pivots(data: FirstPivotBars, policy: FirstPivotPolicy,
                              decision_utc: datetime) -> tuple[tuple[PivotWitness, ...], ...]:
    _validate_windows(data, policy, decision_utc)
    return tuple(tuple(p for p in _prefix_pivots(bars[:-1], policy.structural)
                       if p.known_at <= bars[-1].key.bar_start_utc)
                 for bars in (data.four_hour, data.hourly))
