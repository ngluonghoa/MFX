"""Bounded offline rolling schedule planning; no live clock, quote or position synthesis."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from forex_trading.market_data import Timeframe
from mfx_research.p557_sim_event_windows import EventPivotPlan, EventTriggerPlan, _grid, _SPAN
from mfx_research.p567_sim_event_adapters import EventPullbackPlan, EventFalseBreakPlan, SimEventRecipe

_FAMILY_CLOCKS = {
    "E01": (EventTriggerPlan, Timeframe.D1), "E02": (EventPullbackPlan, Timeframe.M15),
    "E03": (datetime, Timeframe.H1), "E04": (EventPivotPlan, Timeframe.H1),
    "E05": (EventPivotPlan, Timeframe.H1), "E06": (EventTriggerPlan, Timeframe.H4),
    "E07": (EventTriggerPlan, Timeframe.D1), "E08": (EventFalseBreakPlan, Timeframe.H4),
    "P01": (EventTriggerPlan, Timeframe.D1), "P02": (EventPivotPlan, Timeframe.H1),
    "P03": (EventTriggerPlan, Timeframe.D1),
}


def family_clock_stride(recipe: SimEventRecipe) -> timedelta:
    """Minimum aligned translation of the actual family cutoff, not a scan frequency."""
    if type(recipe) is not SimEventRecipe or recipe.pair_id not in _FAMILY_CLOCKS:
        raise ValueError("P647_EXACT_FAMILY_RECIPE")
    shape, frame = _FAMILY_CLOCKS[recipe.pair_id]
    plan = recipe.plan
    if type(plan) is not shape:
        raise ValueError("P647_FAMILY_CLOCK_SHAPE")
    if type(plan) is EventFalseBreakPlan:
        cutoff = plan.pivot.cutoff
        if cutoff != plan.trigger.cutoff:
            raise ValueError("P647_FALSE_BREAK_CUTOFF_DRIFT")
    else:
        cutoff = plan if type(plan) is datetime else plan.cutoff
    _grid(cutoff,_SPAN[frame])
    return _SPAN[frame]
