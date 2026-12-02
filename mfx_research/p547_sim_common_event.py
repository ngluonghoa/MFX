"""Common-event offline SIM feature custody; not market source admission."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from re import fullmatch

from forex_trading.market_data import MarketBar, MarketBarKey
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.p527_sim_catalog_suite import _fingerprint, _source_identity


@dataclass(frozen=True, slots=True)
class SimEventPacket:
    event_id: str
    decision: datetime
    bars: tuple[MarketBar, ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class SimEventFeatures:
    event_id: str
    decision: datetime
    instrument_version: str
    calendar_version: str
    provider_id: str
    bars: tuple[MarketBar, ...] = field(repr=False)
    input_sha256: str


def _slot(bar: MarketBar) -> tuple[str, datetime]:
    return bar.key.timeframe.value, bar.key.bar_start_utc


def compute_sim_event_features(packet: SimEventPacket) -> SimEventFeatures:
    """Seal one bounded, causal, synthetic OHLC inventory, not independent cases."""
    if type(packet) is not SimEventPacket or type(packet.event_id) is not str:
        raise TypeError("P547_EXACT_EVENT_PACKET")
    if fullmatch(r"SIM:[A-Za-z0-9_.:-]{1,124}", packet.event_id) is None:
        raise ValueError("P547_SYNTHETIC_EVENT_ID")
    if type(packet.decision) is not datetime or packet.decision.utcoffset() != timedelta(0):
        raise ValueError("P547_UTC_DECISION")
    if type(packet.bars) is not tuple or not 1 <= len(packet.bars) <= 4096:
        raise ValueError("P547_BOUNDED_EVENT_INVENTORY")
    if any(type(bar) is not MarketBar for bar in packet.bars):
        raise TypeError("P547_EXACT_BAR")
    pair, calendar, provider, _ = _source_identity(packet.bars)
    if calendar != "SIM:UTC-CLOSED":
        raise ValueError("P547_SYNTHETIC_CALENDAR")
    if len({_slot(bar) for bar in packet.bars}) != len(packet.bars):
        raise ValueError("P547_DUPLICATE_EVENT_SLOT")
    lineage: dict[str, tuple[str, str]] = {}
    for bar in packet.bars:
        tf = bar.key.timeframe
        if tf.value not in ("D1", "H4", "H1", "M15"):
            raise ValueError("P547_UNSUPPORTED_EVENT_TIMEFRAME")
        _validate_closed_synthetic((bar,), tf, packet.decision, pair, provider, calendar)
        identity = (bar.observation.stream_id, bar.key.aggregation_version)
        if lineage.setdefault(tf.value, identity) != identity:
            raise ValueError("P547_EVENT_STREAM_DRIFT")
    ordered = tuple(sorted(packet.bars, key=_slot))
    digest = _fingerprint(("MFX:SIM:EVENT:V1", packet.event_id, packet.decision, ordered))
    return SimEventFeatures(packet.event_id, packet.decision, pair, calendar, provider, ordered, digest)
