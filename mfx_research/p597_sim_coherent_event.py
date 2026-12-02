"""Build fully coherent offline SIM event inventories from exact M15 input."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from forex_trading.market_data import (
    BarCoverage, BarLifecycle, BarSide, MarketBar, MarketBarKey, Observation, SourceQuality, Timeframe,
)
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p547_sim_common_event import SimEventPacket, SimEventFeatures, compute_sim_event_features
from mfx_research.p557_sim_event_windows import _SPAN, _grid
from mfx_research.p587_sim_event_aggregation import _fold_rows

_PARENT_TARGETS = (Timeframe.D1, Timeframe.H1, Timeframe.H4)


def seal_m15_event(packet: SimEventPacket) -> SimEventFeatures:
    """Accept only a contiguous exact synthetic M15 inventory, not caller HTF bars."""
    features = compute_sim_event_features(packet)
    if any(b.key.timeframe is not Timeframe.M15 for b in features.bars):
        raise ValueError("P597_ONLY_M15_SOURCE")
    _validate_closed_synthetic(features.bars, Timeframe.M15, features.decision,
                               features.instrument_version, features.provider_id, features.calendar_version)
    return features
