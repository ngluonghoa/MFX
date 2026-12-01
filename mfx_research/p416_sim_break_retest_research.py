"""E05 B5/S7 breakout/retest, offline explicit SIM hypotheses only.

No frozen source numerical approval, provider, cache, broker or signal authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal

from forex_trading.market_data import MarketBar, Timeframe
from forex_trading.quotes import ensure_utc
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p044_sim_range_rejection import _id, _multiple

VERSION = "MFX_P416_SIM_E05_BREAK_RETEST_V1"


@dataclass(frozen=True, slots=True)
class BreakRetestPolicy:
    version: str
    pivot: SyntheticPivotParameters
    h1_tr_period: int
    max_retest_bars: int
    retest_tr_multiple: Decimal
    chase_tr_multiple: Decimal

    def __post_init__(self) -> None:
        _id(self.version, "break_retest_policy")
        if type(self.pivot) is not SyntheticPivotParameters:
            raise TypeError("P416_EXACT_SIM_PIVOT_POLICY")
        if type(self.h1_tr_period) is not int or not 1 <= self.h1_tr_period <= 64:
            raise ValueError("P416_EXPLICIT_PREBREAK_TR_PERIOD")
        if type(self.max_retest_bars) is not int or not 2 <= self.max_retest_bars <= 128:
            raise ValueError("P416_EXPLICIT_BOUNDED_RETEST_WINDOW")
        _multiple(self.retest_tr_multiple, "retest_tr_multiple")
        _multiple(self.chase_tr_multiple, "chase_tr_multiple")


@dataclass(frozen=True, slots=True)
class BreakRetestBars:
    h4: tuple[MarketBar, ...]
    h1: tuple[MarketBar, ...]
    retest: tuple[MarketBar, ...]


def validate_break_retest_windows(bars: BreakRetestBars, policy: BreakRetestPolicy,
                                  decision_utc: datetime) -> datetime:
    if type(bars) is not BreakRetestBars or type(policy) is not BreakRetestPolicy:
        raise TypeError("P416_EXACT_RETEST_INPUTS")
    ensure_utc(decision_utc, "decision_utc")
    width = policy.pivot.left_bars + policy.pivot.right_bars + 2
    for rows, minimum, maximum in ((bars.h4, width, 128),
                                    (bars.h1, max(width, policy.h1_tr_period+2), 128),
                                    (bars.retest, 1, policy.max_retest_bars)):
        if (type(rows) is not tuple or not minimum <= len(rows) <= maximum
                or any(type(b) is not MarketBar for b in rows)):
            raise ValueError("P416_EXACT_BOUNDED_RETEST_HISTORY")
    start = bars.retest[0]
    cutoff = start.key.bar_start_utc
    pair, provider, calendar = (start.key.instrument_version, start.observation.provider_id,
                                start.key.calendar_version)
    if calendar != "SIM:UTC-CLOSED":
        raise ValueError("P416_EXPLICIT_SIM_UTC_GRID")
    for rows, tf, asof in ((bars.h4, Timeframe.H4, cutoff), (bars.h1, Timeframe.H1, cutoff),
                           (bars.retest, Timeframe.M15, decision_utc)):
        _validate_closed_synthetic(rows, tf, asof, pair, provider, calendar)
    if (bars.h1[-1].key.bar_end_utc != cutoff
            or not timedelta(0) <= cutoff - bars.h4[-1].key.bar_end_utc < timedelta(hours=4)):
        raise ValueError("P416_CURRENT_PREKNOWN_BREAKOUT_CONTEXT")
    return cutoff
