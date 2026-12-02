"""Derive coherent SIM parent plans from actual detector input demands."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from forex_trading.market_data import Timeframe
from mfx_research.p547_sim_common_event import SimEventPacket
from mfx_research.p557_sim_event_windows import _EPOCH, _SPAN
from mfx_research.p597_sim_coherent_event import SimParentBuildPlan, SimParentWindow, seal_m15_event

_PARENT_FRAMES = (Timeframe.D1, Timeframe.H1, Timeframe.H4)


def plan_all_complete_parents(source: SimEventPacket) -> SimParentBuildPlan:
    """Only materialize grid-complete parents from actually sealed M15 slots."""
    features = seal_m15_event(source)
    first = features.bars[0].key.bar_start_utc
    last = features.bars[-1].key.bar_end_utc
    windows: list[SimParentWindow] = []
    for tf in _PARENT_FRAMES:
        span = _SPAN[tf]
        start = first+(_EPOCH-first)%span
        end = last-(last-_EPOCH)%span
        if start < end:
            windows.append(SimParentWindow(tf,start,end))
    return SimParentBuildPlan(tuple(windows))
