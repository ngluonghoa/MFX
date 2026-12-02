"""Build fully coherent offline SIM event inventories from exact M15 input."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from forex_trading.market_data import (
    BarCoverage, BarLifecycle, BarSide, MarketBar, MarketBarKey, Observation, SourceQuality, Timeframe,
)
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p547_sim_common_event import SimEventPacket, SimEventFeatures, compute_sim_event_features
from mfx_research.p557_sim_event_windows import _SPAN, _grid
from mfx_research.p587_sim_event_aggregation import (
    _fold_rows, AggregateCheckedDerivedEvent, compute_aggregate_checked_derived_event,
    replay_aggregate_checked_events,
)
from mfx_research.p567_sim_event_adapters import SimEventRecipe
from mfx_research.p577_derived_event_history import DerivedRecipeEvent
from mfx_research.unified_modes import MfxMode, require_candidate_mode

_PARENT_TARGETS = (Timeframe.D1, Timeframe.H1, Timeframe.H4)


def seal_m15_event(packet: SimEventPacket) -> SimEventFeatures:
    """Accept only a contiguous exact synthetic M15 inventory, not caller HTF bars."""
    features = compute_sim_event_features(packet)
    if any(b.key.timeframe is not Timeframe.M15 for b in features.bars):
        raise ValueError("P597_ONLY_M15_SOURCE")
    _validate_closed_synthetic(features.bars, Timeframe.M15, features.decision,
                               features.instrument_version, features.provider_id, features.calendar_version)
    return features


def _source_rows(features: SimEventFeatures, target: Timeframe,
                 start: datetime) -> tuple[MarketBar, ...]:
    if type(target) is not Timeframe or target not in _PARENT_TARGETS:
        raise ValueError("P598_SUPPORTED_PARENT")
    _grid(start, _SPAN[target])
    origin = features.bars[0].key.bar_start_utc
    end = start+_SPAN[target]
    if start < origin or end > features.bars[-1].key.bar_end_utc:
        raise ValueError("P598_COMPLETE_CHILD_WINDOW")
    offset = (start-origin)//_SPAN[Timeframe.M15]
    count = _SPAN[target]//_SPAN[Timeframe.M15]
    rows = features.bars[offset:offset+count]
    if len(rows) != count or rows[0].key.bar_start_utc != start or rows[-1].key.bar_end_utc != end:
        raise ValueError("P598_COMPLETE_CHILD_WINDOW")
    return rows


def _materialize_parent(rows: tuple[MarketBar, ...], target: Timeframe) -> MarketBar:
    witness = _fold_rows(rows, target)
    child = rows[0]
    key = MarketBarKey(child.key.instrument_version, target, witness.start, witness.end,
                       child.key.calendar_version, "SIM:M15-EXACT-FOLD:V1", BarSide.MID)
    obs = Observation(child.observation.provider_id, "SIM:M15-FOLD:"+target.value,
                      "SIM:IN_MEMORY_M15_FOLD", "SIM:"+witness.child_sha256,
                      witness.child_sha256, witness.available_at, witness.available_at,
                      "SIM:UTC", "SYNTHETIC_ONLY")
    return MarketBar(key, obs, 1, witness.available_at, witness.open, witness.high,
                     witness.low, witness.close, BarLifecycle.CLOSED, BarCoverage.COMPLETE, SourceQuality.VERIFIED)


def derive_sim_parent_bar(packet: SimEventPacket, target: Timeframe, start: datetime) -> MarketBar:
    """Materialize synthetic provenance from exact children; never native provenance."""
    return _materialize_parent(_source_rows(seal_m15_event(packet), target, start), target)


@dataclass(frozen=True, slots=True)
class SimParentWindow:
    target: Timeframe
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if type(self.target) is not Timeframe or self.target not in _PARENT_TARGETS:
            raise ValueError("P599_SUPPORTED_TARGET")
        span = _SPAN[self.target]
        _grid(self.start, span)
        _grid(self.end, span)
        if self.end <= self.start or (self.end-self.start)//span > 1024:
            raise ValueError("P599_BOUNDED_WINDOW")

    @property
    def count(self) -> int:
        return (self.end-self.start)//_SPAN[self.target]


@dataclass(frozen=True, slots=True)
class SimParentBuildPlan:
    windows: tuple[SimParentWindow, ...]

    def __post_init__(self) -> None:
        if type(self.windows) is not tuple or not 1 <= len(self.windows) <= 3:
            raise ValueError("P599_BOUNDED_PLAN")
        if any(type(w) is not SimParentWindow for w in self.windows):
            raise TypeError("P599_EXACT_WINDOW")
        targets = tuple(w.target.value for w in self.windows)
        if targets != tuple(sorted(set(targets))):
            raise ValueError("P599_CANONICAL_UNIQUE_TARGETS")


def _build_parents(features: SimEventFeatures, plan: SimParentBuildPlan) -> tuple[MarketBar, ...]:
    if type(plan) is not SimParentBuildPlan:
        raise TypeError("P600_EXACT_BUILD_PLAN")
    if len(features.bars)+sum(w.count for w in plan.windows) > 4096:
        raise ValueError("P600_COMPLETE_EVENT_BOUND")
    return tuple(_materialize_parent(_source_rows(features, w.target, w.start+i*_SPAN[w.target]), w.target)
                 for w in plan.windows for i in range(w.count))


def build_sim_parents(packet: SimEventPacket, plan: SimParentBuildPlan) -> tuple[MarketBar, ...]:
    """Validate and seal the source once, then use exact contiguous indexed slices."""
    return _build_parents(seal_m15_event(packet), plan)


@dataclass(frozen=True, slots=True)
class SimBuiltEvent:
    source_sha256: str
    plan: SimParentBuildPlan
    packet: SimEventPacket = field(repr=False)
    event_sha256: str
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    native_source_admitted: bool = False
    release_ready: bool = False


def build_coherent_sim_event(packet: SimEventPacket, plan: SimParentBuildPlan) -> SimBuiltEvent:
    source = seal_m15_event(packet)
    parents = _build_parents(source, plan)
    built = SimEventPacket(packet.event_id, packet.decision, source.bars+parents, packet.quote)
    features = compute_sim_event_features(built)
    digest = _fingerprint(("MFX:SIM:COHERENT:V1", source.input_sha256, plan, features.input_sha256))
    return SimBuiltEvent(source.input_sha256, plan, built, features.input_sha256, digest)


def verify_coherent_sim_event(receipt: object, packet: SimEventPacket,
                              plan: SimParentBuildPlan) -> SimBuiltEvent:
    expected = build_coherent_sim_event(packet, plan)
    if not _same_typed_receipt(receipt, expected):
        raise ValueError("P602_EXACT_COHERENT_EVENT_REBUILD")
    return expected


@dataclass(frozen=True, slots=True)
class SimSourceRecipeEvent:
    source: SimEventPacket = field(repr=False)
    plan: SimParentBuildPlan
    recipes: tuple[SimEventRecipe, ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class SimSourceDerivedReceipt:
    built: SimBuiltEvent = field(repr=False)
    derived: AggregateCheckedDerivedEvent = field(repr=False)
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    release_ready: bool = False
    market_oos_verified: bool = False


def _source_recipe_event(event: SimSourceRecipeEvent) -> tuple[SimBuiltEvent, DerivedRecipeEvent]:
    if type(event) is not SimSourceRecipeEvent:
        raise TypeError("P603_EXACT_SOURCE_RECIPE_EVENT")
    built = build_coherent_sim_event(event.source, event.plan)
    return built, DerivedRecipeEvent(built.packet, event.recipes)


def _source_derived_receipt(built: SimBuiltEvent,
                            derived: AggregateCheckedDerivedEvent) -> SimSourceDerivedReceipt:
    digest = _fingerprint(("MFX:SIM:SOURCE:DERIVED:V1", built.receipt_sha256, derived.receipt_sha256))
    return SimSourceDerivedReceipt(built, derived, digest)


def compute_source_derived_event(mode: MfxMode, event: SimSourceRecipeEvent) -> SimSourceDerivedReceipt:
    require_candidate_mode(mode)
    built, derived_event = _source_recipe_event(event)
    derived = compute_aggregate_checked_derived_event(mode, derived_event)
    return _source_derived_receipt(built, derived)


def verify_source_derived_event(receipt: object, event: SimSourceRecipeEvent) -> SimSourceDerivedReceipt:
    expected = compute_source_derived_event(MfxMode.VALIDATION, event)
    if not _same_typed_receipt(receipt, expected):
        raise ValueError("P604_EXACT_SOURCE_DERIVED_REBUILD")
    return expected


@dataclass(frozen=True, slots=True)
class SimSourceDerivedReplay:
    receipts: tuple[SimSourceDerivedReceipt, ...] = field(repr=False)
    prefix_sha256: tuple[str, ...]
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def replay_source_derived_events(events: tuple[SimSourceRecipeEvent, ...]) -> SimSourceDerivedReplay:
    if type(events) is not tuple or not 1 <= len(events) <= 64:
        raise ValueError("P605_BOUNDED_SOURCE_REPLAY")
    pairs = tuple(_source_recipe_event(e) for e in events)
    causal = replay_aggregate_checked_events(tuple(derived for _, derived in pairs))
    receipts = tuple(_source_derived_receipt(built, checked)
                     for (built, _), checked in zip(pairs, causal.receipts))
    prefix: list[str] = []
    for receipt, common in zip(receipts, causal.prefix_sha256):
        prior = prefix[-1] if prefix else "GENESIS"
        prefix.append(_fingerprint(("MFX:SIM:SOURCE:REPLAY:V1", prior, common, receipt.receipt_sha256)))
    return SimSourceDerivedReplay(receipts, tuple(prefix))


def append_source_derived_replay(previous: object, history: tuple[SimSourceRecipeEvent, ...],
                                 appended: SimSourceRecipeEvent) -> SimSourceDerivedReplay:
    expected = replay_source_derived_events(history)
    if not _same_typed_receipt(previous, expected):
        raise ValueError("P606_EXACT_PRIOR_SOURCE_REPLAY")
    extended = replay_source_derived_events((*history, appended))
    count = len(history)
    if (not _same_typed_receipt(extended.receipts[:count], expected.receipts)
            or extended.prefix_sha256[:count] != expected.prefix_sha256):
        raise ValueError("P606_SOURCE_REPLAY_PREFIX_DRIFT")
    return extended
