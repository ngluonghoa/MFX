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


from mfx_research.p607_sim_m5_source import SimM5Source, SimM5ProjectionPlan
from mfx_research.p637_sim_rolling_recipe_schedule import SimRollingRecipeTemplate, _verify_template
from mfx_research.p527_sim_catalog_suite import _fingerprint


@dataclass(frozen=True, slots=True)
class SimRollingCadence:
    template_sha256: str
    anchor: datetime
    family_strides: tuple[tuple[str,timedelta], ...]
    minimum_stride: timedelta
    receipt_sha256: str


def compute_rolling_cadence(archive: SimM5Source, template: SimRollingRecipeTemplate) -> SimRollingCadence:
    verified = _verify_template(archive,template)
    strides = tuple((r.pair_id,family_clock_stride(r)) for r in verified.anchor.recipes)
    # All supported UTC synthetic grids divide D1. M30 projection must also align.
    minimum = max(timedelta(minutes=30),*(stride for _,stride in strides))
    if any(minimum % stride for _,stride in strides):
        raise ValueError("P648_INCOMPATIBLE_FAMILY_GRIDS")
    anchor = verified.anchor.window.decision
    digest = _fingerprint(("MFX:SIM:ROLLING:CADENCE:V1",verified.template_sha256,anchor,strides,minimum))
    return SimRollingCadence(verified.template_sha256,anchor,strides,minimum,digest)
