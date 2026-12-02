"""Remaining detector adapters: derive offline SIM windows, never market authority."""
from __future__ import annotations

from dataclasses import replace

from forex_trading.market_data import Timeframe
from mfx_research.p416_sim_break_retest_research import BreakRetestPolicy
from mfx_research.p456_sim_false_break_research import FalseBreakBars, validate_false_break_inputs
from mfx_research.p495_sim_position_protection import SimProtectionBars, validate_sim_protection_context
from mfx_research.p471_sim_major_reversal_research import MajorReversalPolicy
from mfx_research.p506_sim_exhaustion_protection import SimExhaustionBars, validate_sim_exhaustion_context
from mfx_research.p547_sim_common_event import SimEventPacket
from mfx_research.p557_sim_event_windows import (
    EventPivotPlan, EventTriggerPlan, derive_break_retest_event_bars,
    prior_event_window, select_event_window, _pivot_windows, derive_major_event_bars,
)


def derive_false_break_event_bars(packet: SimEventPacket, pivot: EventPivotPlan,
                                  trigger: EventTriggerPlan, policy: BreakRetestPolicy,
                                  range_seed_count: int) -> FalseBreakBars:
    if type(pivot) is not EventPivotPlan or type(trigger) is not EventTriggerPlan:
        raise TypeError("P567_EXACT_FALSE_BREAK_PLANS")
    if (pivot.cutoff, pivot.trigger_end) != (trigger.cutoff, trigger.trigger_end):
        raise ValueError("P567_TRIGGER_PLAN_MISMATCH")
    if trigger.confirm_d1_end != trigger.cutoff:
        raise ValueError("P567_UNUSED_D1_CONFIRM")
    if type(range_seed_count) is not int or not 0 <= range_seed_count <= 64:
        raise ValueError("P567_BOUNDED_RANGE_SEED")
    breakout = derive_break_retest_event_bars(packet, pivot, policy)
    seed = prior_event_window(packet, Timeframe.H1, breakout.h1[0].key.bar_start_utc,
                              range_seed_count) if range_seed_count else ()
    result = FalseBreakBars(
        breakout,
        select_event_window(packet, Timeframe.H1, pivot.cutoff, trigger.confirm_h1_end, packet.decision),
        select_event_window(packet, Timeframe.H4, pivot.cutoff, trigger.confirm_h4_end, packet.decision),
        seed,
    )
    validate_false_break_inputs(result, policy, packet.decision)
    return result


def derive_protection_event_bars(packet: SimEventPacket, plan: EventPivotPlan) -> SimProtectionBars:
    result = SimProtectionBars(*_pivot_windows(packet, plan))
    validate_sim_protection_context(result, packet.decision)
    return result


def derive_exhaustion_event_bars(packet: SimEventPacket, plan: EventTriggerPlan,
                                  policy: MajorReversalPolicy) -> SimExhaustionBars:
    if type(plan) is not EventTriggerPlan:
        raise TypeError("P569_EXACT_EXHAUSTION_PLAN")
    if plan.confirm_d1_end != plan.cutoff:
        raise ValueError("P569_D1_CONFIRM_FORBIDDEN")
    major = derive_major_event_bars(packet, replace(plan, confirm_h1_end=plan.cutoff), policy)
    h1 = select_event_window(packet, Timeframe.H1, plan.cutoff, plan.confirm_h1_end, packet.decision)
    result = SimExhaustionBars(major, h1)
    validate_sim_exhaustion_context(result, policy, packet.decision)
    return result
