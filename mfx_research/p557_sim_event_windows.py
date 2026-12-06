"""Causal window extraction from one sealed offline SIM event."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from forex_trading.market_data import MarketBar, Timeframe
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.p471_sim_major_reversal_research import (
    MajorReversalBars, MajorReversalPolicy, validate_major_reversal_inputs,
)
from mfx_research.p485_sim_countertrend_watch import CountertrendWatchPolicy
from mfx_research.p392_sim_range_stage_research import (
    RangeStageBars, RangeStagePolicy, validate_range_stage_inputs,
)
from mfx_research.p429_sim_compression_research import (
    CompressionBars, CompressionPolicy, validate_compression_windows,
)
from mfx_research.p443_sim_momentum_research import (
    MomentumBars, MomentumPolicy, validate_momentum_windows,
)
from mfx_research.p403_sim_first_pivot_research import FirstPivotBars, FirstPivotPolicy, _validate_windows
from mfx_research.p416_sim_break_retest_research import (
    BreakRetestBars, BreakRetestPolicy, validate_break_retest_windows,
)
from mfx_research.p547_sim_common_event import SimEventPacket, compute_sim_event_features

_SPAN = {Timeframe.M15: timedelta(minutes=15), Timeframe.H1: timedelta(hours=1),
         Timeframe.H4: timedelta(hours=4), Timeframe.D1: timedelta(days=1)}
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def _grid(value: datetime, span: timedelta) -> None:
    # Exact builtin UTC avoids a redundant offset lookup; all other inputs
    # retain the original validation, including custom tzinfo exceptions.
    if type(value) is not datetime or (value.tzinfo is not timezone.utc
                                      and value.utcoffset() != timedelta(0)):
        raise ValueError("P557_UTC_BOUNDARY")
    if (value - _EPOCH) % span:
        raise ValueError("P557_GRID_BOUNDARY")


def select_event_window(packet: SimEventPacket, tf: Timeframe, start: datetime,
                        end: datetime, asof: datetime) -> tuple[MarketBar, ...]:
    """Select every exact contiguous closed slot, never silently skip gaps."""
    features = compute_sim_event_features(packet)
    if type(tf) is not Timeframe or tf not in _SPAN:
        raise ValueError("P557_SUPPORTED_WINDOW_TIMEFRAME")
    span = _SPAN[tf]
    _grid(start, span)
    _grid(end, span)
    if type(asof) is not datetime or asof.utcoffset() != timedelta(0):
        raise ValueError("P557_UTC_ASOF")
    if not start <= end <= asof <= features.decision:
        raise ValueError("P557_CAUSAL_WINDOW_BOUNDS")
    count = (end - start) // span
    if count > 4096:
        raise ValueError("P557_WINDOW_TOO_LARGE")
    rows = tuple(b for b in features.bars if b.key.timeframe is tf
                 and start <= b.key.bar_start_utc < end)
    if tuple(b.key.bar_start_utc for b in rows) != tuple(start + i*span for i in range(count)):
        raise ValueError("P557_MISSING_WINDOW_SLOT")
    if rows:
        _validate_closed_synthetic(rows, tf, asof, features.instrument_version,
                                   features.provider_id, features.calendar_version)
    return rows


def prior_event_window(packet: SimEventPacket, tf: Timeframe, cutoff: datetime,
                       count: int) -> tuple[MarketBar, ...]:
    """Freeze an exact number of prior slots known at the causal cutoff."""
    if type(tf) is not Timeframe or tf not in _SPAN:
        raise ValueError("P558_SUPPORTED_PRIOR_TIMEFRAME")
    if type(count) is not int or not 1 <= count <= 4096:
        raise ValueError("P558_EXACT_PRIOR_COUNT")
    _grid(cutoff, _SPAN[tf])
    return select_event_window(packet, tf, cutoff-count*_SPAN[tf], cutoff, cutoff)


@dataclass(frozen=True, slots=True)
class EventTriggerPlan:
    """Explicit trigger and confirmation boundaries; no caller OHLC."""
    cutoff: datetime
    trigger_end: datetime
    confirm_h1_end: datetime
    confirm_h4_end: datetime
    confirm_d1_end: datetime

    def __post_init__(self) -> None:
        _grid(self.cutoff, _SPAN[Timeframe.M15])
        for end, tf in ((self.trigger_end, Timeframe.M15),
                        (self.confirm_h1_end, Timeframe.H1),
                        (self.confirm_h4_end, Timeframe.H4),
                        (self.confirm_d1_end, Timeframe.D1)):
            _grid(end, _SPAN[Timeframe.M15] if end == self.cutoff else _SPAN[tf])
            if end < self.cutoff:
                raise ValueError("P559_CONFIRM_BEFORE_CUTOFF")
        if self.trigger_end <= self.cutoff:
            raise ValueError("P559_EMPTY_TRIGGER")


def event_trigger_window(packet: SimEventPacket, plan: EventTriggerPlan,
                         maximum: int) -> tuple[MarketBar, ...]:
    if type(plan) is not EventTriggerPlan or type(maximum) is not int or maximum < 1:
        raise ValueError("P559_EXACT_TRIGGER_PLAN")
    if (plan.trigger_end-plan.cutoff)//_SPAN[Timeframe.M15] > maximum:
        raise ValueError("P559_TRIGGER_EXCEEDS_POLICY")
    return select_event_window(packet, Timeframe.M15, plan.cutoff, plan.trigger_end, packet.decision)


def derive_major_event_bars(packet: SimEventPacket, plan: EventTriggerPlan,
                            policy: MajorReversalPolicy) -> MajorReversalBars:
    """E01 consumes only windows derived from the common sealed inventory."""
    if type(plan) is not EventTriggerPlan or type(policy) is not MajorReversalPolicy:
        raise TypeError("P560_EXACT_MAJOR_PROFILE")
    cutoff = plan.cutoff
    if plan.confirm_h1_end != cutoff:
        raise ValueError("P560_UNUSED_H1_CONFIRM")
    result = MajorReversalBars(
        prior_event_window(packet, Timeframe.D1, cutoff, policy.context_count),
        prior_event_window(packet, Timeframe.H4, cutoff, policy.context_count),
        prior_event_window(packet, Timeframe.H1, cutoff, policy.h1_tr_period+1),
        event_trigger_window(packet, plan, policy.max_trigger_bars),
        select_event_window(packet, Timeframe.H4, cutoff, plan.confirm_h4_end, packet.decision),
        select_event_window(packet, Timeframe.D1, cutoff, plan.confirm_d1_end, packet.decision),
    )
    validate_major_reversal_inputs(result, policy, packet.decision)
    return result


def derive_watch_event_bars(packet: SimEventPacket, plan: EventTriggerPlan,
                            policy: CountertrendWatchPolicy) -> MajorReversalBars:
    """P01 watches preknown context and triggers without entry confirmations."""
    if type(policy) is not CountertrendWatchPolicy or type(plan) is not EventTriggerPlan:
        raise TypeError("P561_EXACT_WATCH_PROFILE")
    if (plan.confirm_h1_end, plan.confirm_h4_end, plan.confirm_d1_end) != (plan.cutoff,)*3:
        raise ValueError("P561_WATCH_CONFIRMATION_FORBIDDEN")
    return derive_major_event_bars(packet, plan, policy.structure)


def derive_range_event_bars(packet: SimEventPacket, cutoff: datetime,
                            policy: RangeStagePolicy) -> RangeStageBars:
    """E03 freezes latest H4 and exact H1 context before three M15 slots."""
    if type(policy) is not RangeStagePolicy:
        raise TypeError("P562_EXACT_RANGE_PROFILE")
    _grid(cutoff, _SPAN[Timeframe.H1])
    h4_end = cutoff - (cutoff-_EPOCH)%_SPAN[Timeframe.H4]
    h4 = select_event_window(packet, Timeframe.H4,
                             h4_end-(policy.h4_lookback+1)*_SPAN[Timeframe.H4], h4_end, cutoff)
    h1 = prior_event_window(packet, Timeframe.H1, cutoff, policy.h1.h1_lookback+1)
    rows = select_event_window(packet, Timeframe.M15, cutoff,
                               cutoff+3*_SPAN[Timeframe.M15], packet.decision)
    result = RangeStageBars(h4, h1, (rows[0], rows[1], rows[2]))
    validate_range_stage_inputs(result, policy, packet.decision)
    return result


def derive_compression_event_bars(packet: SimEventPacket, plan: EventTriggerPlan,
                                  policy: CompressionPolicy) -> CompressionBars:
    if type(plan) is not EventTriggerPlan or type(policy) is not CompressionPolicy:
        raise TypeError("P563_EXACT_COMPRESSION_PROFILE")
    cutoff = plan.cutoff
    if plan.confirm_d1_end != cutoff:
        raise ValueError("P563_UNUSED_D1_CONFIRM")
    count = policy.trend_count + policy.compression_count
    result = CompressionBars(
        prior_event_window(packet, Timeframe.H4, cutoff, count),
        prior_event_window(packet, Timeframe.H1, cutoff, count),
        event_trigger_window(packet, plan, policy.max_trigger_bars),
        select_event_window(packet, Timeframe.H1, cutoff, plan.confirm_h1_end, packet.decision),
        select_event_window(packet, Timeframe.H4, cutoff, plan.confirm_h4_end, packet.decision),
    )
    validate_compression_windows(result, policy, packet.decision)
    return result


def derive_momentum_event_bars(packet: SimEventPacket, plan: EventTriggerPlan,
                               policy: MomentumPolicy) -> MomentumBars:
    if type(plan) is not EventTriggerPlan or type(policy) is not MomentumPolicy:
        raise TypeError("P564_EXACT_MOMENTUM_PROFILE")
    cutoff = plan.cutoff
    if plan.confirm_d1_end != cutoff:
        raise ValueError("P564_UNUSED_D1_CONFIRM")
    result = MomentumBars(
        prior_event_window(packet, Timeframe.D1, cutoff, policy.daily_count),
        prior_event_window(packet, Timeframe.H4, cutoff, policy.context_count),
        prior_event_window(packet, Timeframe.H1, cutoff, policy.context_count),
        event_trigger_window(packet, plan, policy.max_m15_bars),
        select_event_window(packet, Timeframe.H1, cutoff, plan.confirm_h1_end, packet.decision),
        select_event_window(packet, Timeframe.H4, cutoff, plan.confirm_h4_end, packet.decision),
    )
    validate_momentum_windows(result, policy, packet.decision)
    return result


@dataclass(frozen=True, slots=True)
class EventPivotPlan:
    cutoff: datetime
    trigger_end: datetime
    h4_count: int
    h1_count: int

    def __post_init__(self) -> None:
        _grid(self.cutoff, _SPAN[Timeframe.H1])
        _grid(self.trigger_end, _SPAN[Timeframe.M15])
        if self.trigger_end <= self.cutoff:
            raise ValueError("P565_EMPTY_PIVOT_TRIGGER")
        if any(type(n) is not int or not 1 <= n <= 128 for n in (self.h4_count, self.h1_count)):
            raise ValueError("P565_EXACT_BOUNDED_CONTEXT_COUNTS")


def _pivot_windows(packet: SimEventPacket, plan: EventPivotPlan
                   ) -> tuple[tuple[MarketBar, ...], tuple[MarketBar, ...], tuple[MarketBar, ...]]:
    if type(plan) is not EventPivotPlan:
        raise TypeError("P565_EXACT_PIVOT_PLAN")
    cutoff = plan.cutoff
    h4_end = cutoff-(cutoff-_EPOCH)%_SPAN[Timeframe.H4]
    h4 = select_event_window(packet, Timeframe.H4, h4_end-plan.h4_count*_SPAN[Timeframe.H4],
                             h4_end, cutoff)
    h1 = prior_event_window(packet, Timeframe.H1, cutoff, plan.h1_count)
    trigger = select_event_window(packet, Timeframe.M15, cutoff, plan.trigger_end, packet.decision)
    return h4, h1, trigger


def derive_first_pivot_event_bars(packet: SimEventPacket, plan: EventPivotPlan,
                                  policy: FirstPivotPolicy) -> FirstPivotBars:
    if type(policy) is not FirstPivotPolicy:
        raise TypeError("P565_EXACT_FIRST_PIVOT_PROFILE")
    result = FirstPivotBars(*_pivot_windows(packet, plan))
    _validate_windows(result, policy, packet.decision)
    return result


def derive_break_retest_event_bars(packet: SimEventPacket, plan: EventPivotPlan,
                                   policy: BreakRetestPolicy) -> BreakRetestBars:
    if type(policy) is not BreakRetestPolicy:
        raise TypeError("P566_EXACT_RETEST_PROFILE")
    result = BreakRetestBars(*_pivot_windows(packet, plan))
    validate_break_retest_windows(result, policy, packet.decision)
    return result
