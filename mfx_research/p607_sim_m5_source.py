"""M5-derived offline SIM reference data; never an early-entry permission."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from forex_trading.market_data import (
    BarCoverage, BarLifecycle, BarSide, MarketBar, MarketBarKey, Observation, SourceQuality, Timeframe,
)
from forex_trading.quotes import Quote
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p527_sim_catalog_suite import _fingerprint, _source_identity
from mfx_research.p547_sim_common_event import SimEventPacket, _validate_event_quote
from mfx_research.p557_sim_event_windows import _grid
from mfx_research.p587_sim_event_aggregation import _fold_rows
from mfx_research.p567_sim_event_adapters import SimEventRecipe
from mfx_research.p597_sim_coherent_event import (
    SimParentBuildPlan, SimSourceRecipeEvent, SimSourceDerivedReceipt, compute_source_derived_event,
    replay_source_derived_events,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from re import fullmatch

_M5 = timedelta(minutes=5)
_TARGET_SPANS = {Timeframe.M15: timedelta(minutes=15), Timeframe.M30: timedelta(minutes=30)}


@dataclass(frozen=True, slots=True)
class SimM5Source:
    event_id: str
    decision: datetime
    bars: tuple[MarketBar, ...] = field(repr=False)
    quote: Quote | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class SimM5Features:
    event_id: str
    decision: datetime
    instrument: str
    provider: str
    bars: tuple[MarketBar, ...] = field(repr=False)
    quote: Quote | None = field(repr=False)
    source_sha256: str
    early_entry_authorized: bool = False


def _validate_reference_row(row: MarketBar, decision: datetime) -> None:
    if (row.key.timeframe is not Timeframe.M5 or row.key.side is not BarSide.MID
            or row.key.calendar_version != "SIM:UTC-CLOSED" or row.revision_number != 1):
        raise ValueError("P607_EXACT_SIM_M5_REFERENCE")
    if (not row.key.instrument_version.startswith("SIM:")
            or not row.observation.provider_id.startswith("SIM:")
            or not row.observation.stream_id.startswith("SIM:")
            or row.observation.license_scope_claim != "SYNTHETIC_ONLY"):
        raise ValueError("P607_SYNTHETIC_SOURCE_ONLY")
    _grid(row.key.bar_start_utc, _M5)
    if (row.lifecycle is not BarLifecycle.CLOSED or row.coverage is not BarCoverage.COMPLETE
            or row.quality is not SourceQuality.VERIFIED):
        raise ValueError("P607_CLOSED_COMPLETE_REFERENCE")
    if max(row.key.bar_end_utc, row.first_known_utc, row.observation.retrieved_at_utc) > decision:
        raise ValueError("P607_FUTURE_REFERENCE")


def _validate_reference_chain(rows: tuple[MarketBar, ...]) -> None:
    first = rows[0]
    lineage = (first.observation.stream_id, first.key.aggregation_version)
    for i, row in enumerate(rows):
        if (row.observation.stream_id, row.key.aggregation_version) != lineage:
            raise ValueError("P607_REFERENCE_LINEAGE_DRIFT")
        if row.key.bar_start_utc != first.key.bar_start_utc+i*_M5:
            raise ValueError("P607_REFERENCE_GAP_OR_DUPLICATE")
        if i and row.first_known_utc < rows[i-1].first_known_utc:
            raise ValueError("P607_REFERENCE_CLOCK_ORDER")


def seal_sim_m5_source(source: SimM5Source) -> SimM5Features:
    if type(source) is not SimM5Source or type(source.event_id) is not str:
        raise TypeError("P607_EXACT_M5_SOURCE")
    if fullmatch(r"SIM:[A-Za-z0-9_.:-]{1,124}", source.event_id) is None:
        raise ValueError("P607_SIM_EVENT_ID")
    if type(source.decision) is not datetime or source.decision.utcoffset() != timedelta(0):
        raise ValueError("P607_UTC_DECISION")
    if type(source.bars) is not tuple or not 1 <= len(source.bars) <= 12288:
        raise ValueError("P607_BOUNDED_REFERENCE_SOURCE")
    if any(type(row) is not MarketBar for row in source.bars):
        raise TypeError("P607_EXACT_MARKET_BAR")
    pair, _, provider, _ = _source_identity(source.bars)
    rows = tuple(sorted(source.bars, key=lambda b: b.key.bar_start_utc))
    for row in rows:
        _validate_reference_row(row, source.decision)
    _validate_reference_chain(rows)
    _validate_event_quote(source.quote, provider, source.decision)
    digest = _fingerprint(("MFX:SIM:M5:REFERENCE:V1", source.event_id, source.decision, rows, source.quote))
    return SimM5Features(source.event_id, source.decision, pair, provider, rows, source.quote, digest)


def _reference_window(features: SimM5Features, start: datetime, end: datetime,
                      asof: datetime) -> tuple[MarketBar, ...]:
    _grid(start, _M5)
    _grid(end, _M5)
    if type(asof) is not datetime or asof.utcoffset() != timedelta(0):
        raise ValueError("P608_UTC_ASOF")
    if not start < end <= asof <= features.decision:
        raise ValueError("P608_CAUSAL_WINDOW")
    origin = features.bars[0].key.bar_start_utc
    offset, count = (start-origin)//_M5, (end-start)//_M5
    if offset < 0 or offset+count > len(features.bars):
        raise ValueError("P608_COMPLETE_REFERENCE_WINDOW")
    rows = features.bars[offset:offset+count]
    if any(max(b.first_known_utc, b.observation.retrieved_at_utc) > asof for b in rows):
        raise ValueError("P608_REFERENCE_NOT_KNOWN_AT_ASOF")
    return rows


def select_m5_reference_window(source: SimM5Source, start: datetime, end: datetime,
                               asof: datetime) -> tuple[MarketBar, ...]:
    return _reference_window(seal_sim_m5_source(source), start, end, asof)


def _m5_parent(features: SimM5Features, target: Timeframe, start: datetime,
               asof: datetime) -> MarketBar:
    if type(target) is not Timeframe or target not in _TARGET_SPANS:
        raise ValueError("P609_SUPPORTED_REFERENCE_PARENT")
    _grid(start, _TARGET_SPANS[target])
    rows = _reference_window(features, start, start+_TARGET_SPANS[target], asof)
    witness = _fold_rows(rows, target)
    key = MarketBarKey(features.instrument, target, witness.start, witness.end,
                       "SIM:UTC-CLOSED", "SIM:M5-EXACT-FOLD:V1", BarSide.MID)
    obs = Observation(features.provider, "SIM:M5-FOLD:"+target.value, "SIM:IN_MEMORY_M5_FOLD",
                      "SIM:"+witness.child_sha256, witness.child_sha256, witness.available_at,
                      witness.available_at, "SIM:UTC", "SYNTHETIC_ONLY")
    return MarketBar(key, obs, 1, witness.available_at, witness.open, witness.high, witness.low,
                     witness.close, BarLifecycle.CLOSED, BarCoverage.COMPLETE, SourceQuality.VERIFIED)


def derive_m5_reference_parent(source: SimM5Source, target: Timeframe, start: datetime,
                               asof: datetime) -> MarketBar:
    return _m5_parent(seal_sim_m5_source(source), target, start, asof)


@dataclass(frozen=True, slots=True)
class SimM5ProjectionPlan:
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        _grid(self.start, _TARGET_SPANS[Timeframe.M30])
        _grid(self.end, _TARGET_SPANS[Timeframe.M30])
        if not self.start < self.end or (self.end-self.start)//_TARGET_SPANS[Timeframe.M15] > 4096:
            raise ValueError("P610_BOUNDED_PROJECTION")


def _project_reference_parents(features: SimM5Features, plan: SimM5ProjectionPlan,
                                target: Timeframe) -> tuple[MarketBar, ...]:
    if type(plan) is not SimM5ProjectionPlan:
        raise TypeError("P610_EXACT_PROJECTION_PLAN")
    if (plan.start, plan.end) != (features.bars[0].key.bar_start_utc, features.bars[-1].key.bar_end_utc):
        raise ValueError("P610_EXACT_SOURCE_COVERAGE")
    span = _TARGET_SPANS[target]
    return tuple(_m5_parent(features, target, plan.start+i*span, features.decision)
                 for i in range((plan.end-plan.start)//span))


def project_m5_to_m15(source: SimM5Source, plan: SimM5ProjectionPlan) -> SimEventPacket:
    features = seal_sim_m5_source(source)
    m15 = _project_reference_parents(features, plan, Timeframe.M15)
    return SimEventPacket(features.event_id, features.decision, m15, features.quote)


@dataclass(frozen=True, slots=True)
class SimM30Crosscheck:
    direct: MarketBar = field(repr=False)
    via_m15_sha256: str
    matched: bool


def _crosscheck_m30(direct: MarketBar, m15: tuple[MarketBar, ...]) -> SimM30Crosscheck:
    witness = _fold_rows(m15, Timeframe.M30)
    matched = (direct.open, direct.high, direct.low, direct.close, direct.first_known_utc,
               direct.key.bar_start_utc, direct.key.bar_end_utc) == (
                   witness.open, witness.high, witness.low, witness.close, witness.available_at,
                   witness.start, witness.end)
    return SimM30Crosscheck(direct, witness.child_sha256, matched)


def compare_m5_m30_hierarchy(source: SimM5Source, start: datetime) -> SimM30Crosscheck:
    features = seal_sim_m5_source(source)
    m30 = _m5_parent(features, Timeframe.M30, start, features.decision)
    m15 = tuple(_m5_parent(features, Timeframe.M15, start+i*_TARGET_SPANS[Timeframe.M15], features.decision)
                for i in range(2))
    return _crosscheck_m30(m30, m15)


@dataclass(frozen=True, slots=True)
class SimM5Projection:
    source_sha256: str
    plan: SimM5ProjectionPlan
    m15: SimEventPacket = field(repr=False)
    m30: tuple[SimM30Crosscheck, ...] = field(repr=False)
    receipt_sha256: str
    early_entry_authorized: bool = False
    native_source_admitted: bool = False


def project_m5_reference(source: SimM5Source, plan: SimM5ProjectionPlan) -> SimM5Projection:
    features = seal_sim_m5_source(source)
    m15 = _project_reference_parents(features, plan, Timeframe.M15)
    m30 = _project_reference_parents(features, plan, Timeframe.M30)
    checks = tuple(_crosscheck_m30(parent, m15[i*2:i*2+2]) for i,parent in enumerate(m30))
    if not all(c.matched for c in checks):
        raise ValueError("P612_M30_HIERARCHY_MISMATCH")
    packet = SimEventPacket(features.event_id, features.decision, m15, features.quote)
    digest = _fingerprint(("MFX:SIM:M5:PROJECTION:V1", features.source_sha256, plan, packet, checks))
    return SimM5Projection(features.source_sha256, plan, packet, checks, digest)


@dataclass(frozen=True, slots=True)
class SimSixFrameRecipeEvent:
    source: SimM5Source = field(repr=False)
    projection: SimM5ProjectionPlan
    parents: SimParentBuildPlan
    recipes: tuple[SimEventRecipe, ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class SimSixFrameReceipt:
    projection: SimM5Projection = field(repr=False)
    computed: SimSourceDerivedReceipt = field(repr=False)
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    early_entry_authorized: bool = False
    market_oos_verified: bool = False
    release_ready: bool = False


def _six_frame_event(event: SimSixFrameRecipeEvent) -> tuple[SimM5Projection, SimSourceRecipeEvent]:
    if type(event) is not SimSixFrameRecipeEvent or type(event.parents) is not SimParentBuildPlan:
        raise TypeError("P613_EXACT_SIX_FRAME_EVENT")
    if tuple(w.target for w in event.parents.windows) != (Timeframe.D1, Timeframe.H1, Timeframe.H4):
        raise ValueError("P613_ALL_HIGHER_FRAME_REFERENCES_REQUIRED")
    projected = project_m5_reference(event.source, event.projection)
    return projected, SimSourceRecipeEvent(projected.m15, event.parents, event.recipes)


def _six_frame_receipt(projection: SimM5Projection, computed: SimSourceDerivedReceipt) -> SimSixFrameReceipt:
    digest = _fingerprint(("MFX:SIM:SIX:FRAME:V1", projection.receipt_sha256, computed.receipt_sha256))
    return SimSixFrameReceipt(projection, computed, digest)


def compute_six_frame_event(mode: MfxMode, event: SimSixFrameRecipeEvent) -> SimSixFrameReceipt:
    require_candidate_mode(mode)
    projection, derived = _six_frame_event(event)
    return _six_frame_receipt(projection, compute_source_derived_event(mode, derived))


def verify_six_frame_event(receipt: object, event: SimSixFrameRecipeEvent) -> SimSixFrameReceipt:
    expected = compute_six_frame_event(MfxMode.VALIDATION, event)
    if not _same_typed_receipt(receipt, expected):
        raise ValueError("P614_EXACT_SIX_FRAME_REBUILD")
    return expected


@dataclass(frozen=True, slots=True)
class SimSixFrameReplay:
    receipts: tuple[SimSixFrameReceipt, ...] = field(repr=False)
    prefix_sha256: tuple[str, ...]
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def _extend_m5_reference(previous: SimM5Features, current: SimM5Features,
                         inventory: dict[datetime, MarketBar]) -> None:
    if current.decision <= previous.decision or (current.instrument,current.provider) != (
            previous.instrument,previous.provider):
        raise ValueError("P615_M5_SOURCE_OR_CLOCK_DRIFT")
    for row in current.bars:
        start = row.key.bar_start_utc
        if start in inventory:
            if not _same_typed_receipt(inventory[start], row):
                raise ValueError("P615_M5_REFERENCE_REVISED")
        elif max(row.first_known_utc,row.observation.retrieved_at_utc) <= previous.decision:
            raise ValueError("P615_RETROACTIVE_M5_REFERENCE")
        inventory[start] = row


def replay_six_frame_events(events: tuple[SimSixFrameRecipeEvent, ...]) -> SimSixFrameReplay:
    if type(events) is not tuple or not 1 <= len(events) <= 64:
        raise ValueError("P615_BOUNDED_SIX_FRAME_REPLAY")
    pairs = tuple(_six_frame_event(e) for e in events)
    features = tuple(seal_sim_m5_source(e.source) for e in events)
    inventory = {b.key.bar_start_utc:b for b in features[0].bars}
    for prev, cur in zip(features, features[1:]):
        _extend_m5_reference(prev, cur, inventory)
    replay = replay_source_derived_events(tuple(derived for _,derived in pairs))
    receipts = tuple(_six_frame_receipt(projected,computed)
                     for (projected,_),computed in zip(pairs,replay.receipts))
    chain: list[str] = []
    for receipt, common in zip(receipts,replay.prefix_sha256):
        prior = chain[-1] if chain else "GENESIS"
        chain.append(_fingerprint(("MFX:SIM:SIX:REPLAY:V1",prior,common,receipt.receipt_sha256)))
    return SimSixFrameReplay(receipts,tuple(chain))


def append_six_frame_replay(previous: object, history: tuple[SimSixFrameRecipeEvent, ...],
                            appended: SimSixFrameRecipeEvent) -> SimSixFrameReplay:
    expected = replay_six_frame_events(history)
    if not _same_typed_receipt(previous, expected):
        raise ValueError("P616_EXACT_PRIOR_SIX_FRAME_REPLAY")
    extended = replay_six_frame_events((*history, appended))
    size = len(history)
    if (not _same_typed_receipt(extended.receipts[:size],expected.receipts)
            or extended.prefix_sha256[:size] != expected.prefix_sha256):
        raise ValueError("P616_SIX_FRAME_PREFIX_DRIFT")
    return extended
