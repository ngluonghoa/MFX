"""S8/FX-B11 exhaustion protection on explicit offline synthetic evidence only."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from forex_trading.market_data import MarketBar, Timeframe
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.p471_sim_major_reversal_research import MajorReversalBars, MajorReversalPolicy, validate_major_reversal_inputs, _major_continuing_stream

from forex_trading.quotes import ensure_utc
from mfx_research.p030_approved_nonentry_design import read_22_zone_design_manifest
from mfx_research.p495_sim_position_protection import SimOpenProtectionPosition, SimProtectionRole

VERSION = "MFX_P506_SIM_EXHAUSTION_PROTECTION_V1"


def observe_sim_exhaustion_role(label: str, position: SimOpenProtectionPosition | None,
                                 decision: datetime) -> SimProtectionRole:
    if type(label) is not str or label not in ("S8","FX-B11"):
        raise ValueError("P506_ONLY_EXHAUSTION_PAIR")
    ensure_utc(decision,"decision")
    role=read_22_zone_design_manifest()
    side="LONG" if label=="S8" else "SHORT"
    zone=next(z for z in role.zones if z.label==label)
    if zone.purpose!="EXIT_"+side+"_WARNING_ONLY" or zone.can_open_new_position:
        raise ValueError("P506_SEALED_EXHAUSTION_ROLE")
    if position is None:
        return SimProtectionRole(label,side,None,False)
    if type(position) is not SimOpenProtectionPosition:
        raise TypeError("P506_TYPED_SIM_POSITION")
    if position.side!=side or position.known_at>decision:
        raise ValueError("P506_CAUSAL_POSITION_SIDE")
    return SimProtectionRole(label,side,position,True)


@dataclass(frozen=True, slots=True)
class SimExhaustionBars:
    major: MajorReversalBars
    confirm_h1: tuple[MarketBar,...]


def validate_sim_exhaustion_context(data: SimExhaustionBars, policy: MajorReversalPolicy,
                                     decision: datetime) -> datetime:
    if type(data) is not SimExhaustionBars:
        raise TypeError("P507_TYPED_EXHAUSTION_CONTEXT")
    cutoff=validate_major_reversal_inputs(data.major,policy,decision)
    if data.major.confirm_d1:
        raise ValueError("P507_NO_D1_CONFIRMATION")
    if type(data.confirm_h1) is not tuple or len(data.confirm_h1)>96:
        raise ValueError("P507_BOUNDED_H1_CONFIRMATION")
    first=data.major.m15[0]
    if first.key.instrument_version!="SIM:EURUSD":
        raise ValueError("P507_SIM_EURUSD_ONLY")
    if data.confirm_h1:
        _validate_closed_synthetic(data.confirm_h1,Timeframe.H1,decision,
                  first.key.instrument_version,first.observation.provider_id,first.key.calendar_version)
        _major_continuing_stream(data.major.h1,data.confirm_h1)
    return cutoff
