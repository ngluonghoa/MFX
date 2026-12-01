"""E08 FX-B9/S6 offline SIM false-break research; never source numerical approval.

FX-B9 is MFX-only and S6's return-to-range wording is not a numeric mirror.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from forex_trading.market_data import MarketBar, Timeframe
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.p416_sim_break_retest_research import (
    BreakRetestBars, BreakRetestPolicy, BreakRetestContext,
    compute_break_retest_context, validate_break_retest_windows,
)

VERSION = "MFX_P456_SIM_E08_FALSE_BREAK_V1"


@dataclass(frozen=True, slots=True)
class FalseBreakBars:
    breakout: BreakRetestBars
    confirm_h1: tuple[MarketBar, ...]
    confirm_h4: tuple[MarketBar, ...]


def _validate_false_break_confirmation(prior: tuple[MarketBar, ...],
                                      rows: tuple[MarketBar, ...], tf: Timeframe,
                                      decision: datetime) -> None:
    if type(rows) is not tuple or len(rows) > 64 or any(type(b) is not MarketBar for b in rows):
        raise ValueError("P456_EXACT_BOUNDED_CONFIRMATIONS")
    if not rows:
        return
    last = prior[-1]
    _validate_closed_synthetic(rows, tf, decision, last.key.instrument_version,
                               last.observation.provider_id, last.key.calendar_version)
    first = rows[0]
    if (first.key.bar_start_utc != last.key.bar_end_utc
            or first.observation.stream_id != last.observation.stream_id
            or first.key.aggregation_version != last.key.aggregation_version
            or first.first_known_utc < last.first_known_utc):
        raise ValueError("P456_CONFIRMATION_LINEAGE")


def validate_false_break_inputs(data: FalseBreakBars, policy: BreakRetestPolicy,
                                decision: datetime) -> datetime:
    if type(data) is not FalseBreakBars:
        raise TypeError("P456_TYPED_FALSE_BREAK_INPUTS")
    cutoff = validate_break_retest_windows(data.breakout, policy, decision)
    if data.breakout.h4[-1].key.bar_end_utc != cutoff:
        raise ValueError("P456_COMMON_H1_H4_BREAKOUT_CUTOFF")
    _validate_false_break_confirmation(data.breakout.h1, data.confirm_h1, Timeframe.H1, decision)
    _validate_false_break_confirmation(data.breakout.h4, data.confirm_h4, Timeframe.H4, decision)
    return cutoff


@dataclass(frozen=True, slots=True)
class FalseBreakContext:
    rule: str
    breakout: BreakRetestContext
    level: Decimal
    known_at: datetime


def _false_break_rule(rule: str) -> str:
    if type(rule) is not str or rule not in ("FX-B9", "S6"):
        raise ValueError("P457_ONLY_E08_FALSE_BREAK")
    return "S7" if rule == "FX-B9" else "B5"


def observe_false_break_context(rule: str, data: FalseBreakBars, policy: BreakRetestPolicy,
                                decision: datetime) -> FalseBreakContext | None:
    breakout_rule = _false_break_rule(rule)
    validate_false_break_inputs(data, policy, decision)
    ctx = compute_break_retest_context(breakout_rule, data.breakout, policy, decision)
    if ctx is None:
        return None
    pivots = (ctx.h1.pivot.price, ctx.h4.pivot.price)
    level = max(pivots) if rule == "FX-B9" else min(pivots)
    return FalseBreakContext(rule, ctx, level, ctx.known_at)
