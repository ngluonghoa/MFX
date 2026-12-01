"""B4/S5 first pullback pivot after a structural reversal: SIM only.

Explicit unapproved research hypotheses, not original numerical parity.
No provider, cache, trade, release or publication authority.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from forex_trading.market_data import MarketBar, Timeframe
from forex_trading.quotes import ensure_utc
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p044_sim_range_rejection import _id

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
