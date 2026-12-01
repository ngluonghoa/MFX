"""S8/FX-B11 exhaustion protection on explicit offline synthetic evidence only."""
from __future__ import annotations

from datetime import datetime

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
