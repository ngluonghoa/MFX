"""Offline SIM catalog family computation, never a live signal or release."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from forex_trading.market_data import MarketBar
from mfx_research.causal_multitf_context import SyntheticMultiTfBars
from mfx_research.mfx_b2s2_confirmed_policy_v2 import (
    MfxB2S2V2ClosedResearch, MfxConfirmedB2S2V2Policy,
    compute_mfx_b2s2_v2_closed_candidate,
)
from mfx_research.offline_ema_signals import CandidateAction


@dataclass(frozen=True, slots=True)
class SimB2S2FamilyEvidence:
    """Two actual Option-B draft evaluations of one identical SIM packet."""

    long: MfxB2S2V2ClosedResearch = field(repr=False)
    short: MfxB2S2V2ClosedResearch = field(repr=False)
    decision: datetime
    conflict: bool
    pair_id: str = "E02"
    original_source_obligations_pending: int = 36
    source_numeric_approved: bool = False
    action: str = "NO_SIGNAL"
    may_publish: bool = False
    release_ready: bool = False


def compute_b2s2_family(
    bars: SyntheticMultiTfBars, history: tuple[MarketBar, ...],
    policy: MfxConfirmedB2S2V2Policy, decision: datetime,
) -> SimB2S2FamilyEvidence:
    """Do not use a reflected price scenario as the opposite real input."""
    long = compute_mfx_b2s2_v2_closed_candidate("B2", bars, history, policy, decision)
    short = compute_mfx_b2s2_v2_closed_candidate("S2", bars, history, policy, decision)
    return SimB2S2FamilyEvidence(
        long, short, decision,
        long.experimental_action is CandidateAction.BUY
        and short.experimental_action is CandidateAction.SELL,
    )
