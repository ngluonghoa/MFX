"""Common-event offline SIM feature custody; not market source admission."""
from __future__ import annotations

from dataclasses import dataclass, field, fields, is_dataclass
from datetime import datetime, timedelta
from re import fullmatch

from forex_trading.market_data import MarketBar, MarketBarKey
from forex_trading.quotes import Quote, QuoteQuality
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from mfx_research.p030_approved_nonentry_design import read_22_zone_design_manifest
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.causal_multitf_context import _validate_closed_synthetic
from mfx_research.p527_sim_catalog_suite import (
    SimCaseEvidence, SimCatalogLabel, SimFamilyScenario, compute_case_evidence,
    _ENTRY, _NONENTRY, _fingerprint, _market_bars, _project_pair, _scenario_shape, _source_identity,
)


@dataclass(frozen=True, slots=True)
class SimEventPacket:
    event_id: str
    decision: datetime
    bars: tuple[MarketBar, ...] = field(repr=False)
    quote: Quote | None = field(default=None, repr=False)


@dataclass(frozen=True, slots=True)
class SimEventFeatures:
    event_id: str
    decision: datetime
    instrument_version: str
    calendar_version: str
    provider_id: str
    bars: tuple[MarketBar, ...] = field(repr=False)
    input_sha256: str
    quote: Quote | None = field(default=None, repr=False)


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
    _validate_event_quote(packet.quote, provider, packet.decision)
    ordered = tuple(sorted(packet.bars, key=_slot))
    digest = _fingerprint(("MFX:SIM:EVENT:V1", packet.event_id, packet.decision, ordered, packet.quote))
    return SimEventFeatures(packet.event_id, packet.decision, pair, calendar, provider, ordered, digest, packet.quote)


def _bind_family(features: SimEventFeatures, scenario: SimFamilyScenario) -> None:
    """Every detector OHLC input must be the exact record in the shared inventory."""
    if type(scenario) is not SimFamilyScenario or type(scenario.pair_id) is not str:
        raise TypeError("P548_EXACT_FAMILY_SCENARIO")
    dispatch = _ENTRY | _NONENTRY
    if scenario.pair_id not in dispatch:
        raise ValueError("P548_UNKNOWN_EVENT_FAMILY")
    count, clock_index, _ = dispatch[scenario.pair_id]
    if _scenario_shape(scenario, count, clock_index) != features.decision:
        raise ValueError("P548_EVENT_CLOCK_MISMATCH")
    _bind_quotes(features, scenario)
    index: dict[MarketBarKey, MarketBar] = {bar.key: bar for bar in features.bars}
    used = _market_bars(scenario.args)
    if not used:
        raise ValueError("P548_EVENT_FAMILY_HAS_NO_BARS")
    for bar in used:
        if bar.key not in index or not _same_typed_receipt(index[bar.key], bar):
            raise ValueError("P548_EVENT_BAR_NOT_EXACT")


def bind_sim_event_family(packet: SimEventPacket, scenario: SimFamilyScenario) -> str:
    features = compute_sim_event_features(packet)
    _bind_family(features, scenario)
    return _fingerprint((features.input_sha256, scenario))


def _validate_event_quote(quote: Quote | None, provider: str, decision: datetime) -> None:
    if quote is None:
        return
    if (type(quote) is not Quote or quote.provider != provider
            or not quote.source_revision.startswith("SIM:")
            or quote.quality is not QuoteQuality.VERIFIED
            or quote.first_known_utc > decision):
        raise ValueError("P549_EXACT_CAUSAL_SIM_QUOTE")


def _quotes(value: object) -> tuple[Quote, ...]:
    if type(value) is Quote:
        return (value,)
    if type(value) is tuple:
        return tuple(q for item in value for q in _quotes(item))
    if is_dataclass(value) and not isinstance(value, type):
        return tuple(q for f in fields(value) for q in _quotes(getattr(value, f.name)))
    return ()


def _bind_quotes(features: SimEventFeatures, scenario: SimFamilyScenario) -> None:
    for quote in _quotes(scenario.args):
        if not _same_typed_receipt(quote, features.quote):
            raise ValueError("P549_FAMILY_QUOTE_NOT_EVENT_QUOTE")


@dataclass(frozen=True, slots=True)
class SimEventFamilyEvidence:
    event_sha256: str
    binding_sha256: str
    case: SimCaseEvidence = field(repr=False)
    action: str = "NO_SIGNAL"
    may_trade: bool = False
    may_publish: bool = False


def _compute_bound_family(features: SimEventFeatures, scenario: SimFamilyScenario) -> SimEventFamilyEvidence:
    _bind_family(features, scenario)
    case = compute_case_evidence(scenario)
    binding = _fingerprint((features.input_sha256, scenario))
    return SimEventFamilyEvidence(features.input_sha256, binding, case)


def compute_sim_event_family(packet: SimEventPacket, scenario: SimFamilyScenario) -> SimEventFamilyEvidence:
    return _compute_bound_family(compute_sim_event_features(packet), scenario)


@dataclass(frozen=True, slots=True)
class SimEventFamilySuite:
    features: SimEventFeatures = field(repr=False)
    families: tuple[SimEventFamilyEvidence, ...] = field(repr=False)
    action: str = "NO_SIGNAL"
    may_trade: bool = False
    may_publish: bool = False


def compute_sim_event_suite(packet: SimEventPacket,
                            scenarios: tuple[SimFamilyScenario, ...]) -> SimEventFamilySuite:
    """Multiple supported families may consume disjoint windows of one actual SIM event."""
    if type(scenarios) is not tuple or not 2 <= len(scenarios) <= 11:
        raise ValueError("P551_MULTIPLE_EVENT_FAMILIES_REQUIRED")
    if any(type(s) is not SimFamilyScenario or type(s.pair_id) is not str
           or type(s.case_id) is not str for s in scenarios):
        raise TypeError("P551_EXACT_TYPED_FAMILIES")
    if len({s.pair_id for s in scenarios}) != len(scenarios):
        raise ValueError("P551_DUPLICATE_EVENT_FAMILY")
    if len({s.case_id for s in scenarios}) != len(scenarios):
        raise ValueError("P551_DUPLICATE_CASE_ID")
    features = compute_sim_event_features(packet)
    families = tuple(_compute_bound_family(features, s) for s in sorted(scenarios, key=lambda s: s.pair_id))
    return SimEventFamilySuite(features, families)


@dataclass(frozen=True, slots=True)
class SimEventProjection:
    event_sha256: str
    labels: tuple[SimCatalogLabel, ...]
    evaluated_pairs: tuple[str, ...]
    unevaluated_pairs: tuple[str, ...]
    action: str = "NO_SIGNAL"
    may_publish: bool = False


def _project_event(suite: SimEventFamilySuite) -> SimEventProjection:
    manifest = read_22_zone_design_manifest()
    zones = {z.label: z for z in manifest.zones}
    labels = tuple(row for family in suite.families
                   for row in _project_pair(family.case, zones, manifest.original_labels))
    pairs = tuple(f.case.pair_id for f in suite.families)
    missing = tuple(sorted((set(_ENTRY) | set(_NONENTRY)) - set(pairs)))
    return SimEventProjection(suite.features.input_sha256, labels, pairs, missing)


def project_sim_event(packet: SimEventPacket,
                      scenarios: tuple[SimFamilyScenario, ...]) -> SimEventProjection:
    return _project_event(compute_sim_event_suite(packet, scenarios))


@dataclass(frozen=True, slots=True)
class SimEventRoleReview:
    entry_long: tuple[str, ...]
    entry_short: tuple[str, ...]
    watch_only: tuple[str, ...]
    exit_long_warning: tuple[str, ...]
    exit_short_warning: tuple[str, ...]
    opposing_entry_pairs: tuple[tuple[str, str], ...]
    action: str = "NO_SIGNAL"
    may_auto_exit: bool = False
    may_open_position: bool = False


def _role_review(projection: SimEventProjection) -> SimEventRoleReview:
    def observed(role: str) -> tuple[str, ...]:
        return tuple(sorted(row.label for row in projection.labels
                            if row.design_role == role and row.observed))

    long = observed("ENTRY_LONG_CANDIDATE")
    short = observed("ENTRY_SHORT_CANDIDATE")
    return SimEventRoleReview(long, short, observed("WATCH_ONLY"),
                              observed("EXIT_LONG_WARNING_ONLY"),
                              observed("EXIT_SHORT_WARNING_ONLY"),
                              tuple((a, b) for a in long for b in short))


def review_sim_event_roles(packet: SimEventPacket,
                           scenarios: tuple[SimFamilyScenario, ...]) -> SimEventRoleReview:
    """Observe opposing entry candidates only; no ranking, netting or orders."""
    return _role_review(project_sim_event(packet, scenarios))


@dataclass(frozen=True, slots=True)
class SimEventReceipt:
    suite: SimEventFamilySuite = field(repr=False)
    projection: SimEventProjection
    roles: SimEventRoleReview
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    source_numeric_approved: bool = False
    release_ready: bool = False


def compute_sim_event_receipt(packet: SimEventPacket,
                              scenarios: tuple[SimFamilyScenario, ...]) -> SimEventReceipt:
    suite = compute_sim_event_suite(packet, scenarios)
    projection = _project_event(suite)
    roles = _role_review(projection)
    digest = _fingerprint(("MFX:SIM:EVENT:RECEIPT:V1", suite, projection, roles))
    return SimEventReceipt(suite, projection, roles, digest)


def verify_sim_event_receipt(receipt: object, packet: SimEventPacket,
                             scenarios: tuple[SimFamilyScenario, ...]) -> SimEventReceipt:
    expected = compute_sim_event_receipt(packet, scenarios)
    if not _same_typed_receipt(receipt, expected):
        raise ValueError("P554_EVENT_RECEIPT_EXACT_REBUILD")
    return expected


@dataclass(frozen=True, slots=True)
class SimEventModeReceipt:
    mode: MfxMode
    candidate: SimEventReceipt = field(repr=False)
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    may_publish: bool = False
    release_ready: bool = False


def compute_sim_event_in_mode(mode: MfxMode, packet: SimEventPacket,
                              scenarios: tuple[SimFamilyScenario, ...]) -> SimEventModeReceipt:
    """Research and Validation use identical candidate code; Production stays blocked."""
    require_candidate_mode(mode)
    return SimEventModeReceipt(mode, compute_sim_event_receipt(packet, scenarios))


@dataclass(frozen=True, slots=True)
class SimEventReplay:
    receipts: tuple[SimEventReceipt, ...] = field(repr=False)
    prefix_sha256: tuple[str, ...]
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def _extend_event_inventory(previous: SimEventFeatures, current: SimEventFeatures,
                            inventory: dict[tuple[str, datetime], MarketBar]) -> None:
    if current.decision <= previous.decision:
        raise ValueError("P556_EVENT_CLOCK_NOT_ADVANCED")
    if (current.instrument_version, current.calendar_version, current.provider_id) != (
            previous.instrument_version, previous.calendar_version, previous.provider_id):
        raise ValueError("P556_EVENT_SOURCE_CHANGED")
    for bar in current.bars:
        slot = _slot(bar)
        if slot in inventory:
            if not _same_typed_receipt(bar, inventory[slot]):
                raise ValueError("P556_EVENT_HISTORY_REVISED")
        elif max(bar.first_known_utc, bar.observation.retrieved_at_utc) <= previous.decision:
            raise ValueError("P556_RETROACTIVE_EVENT_HISTORY")
        inventory[slot] = bar


def replay_sim_events(
    events: tuple[tuple[SimEventPacket, tuple[SimFamilyScenario, ...]], ...],
) -> SimEventReplay:
    """Chronological validation of shared-event receipts; never market OOS proof."""
    if type(events) is not tuple or not 1 <= len(events) <= 64:
        raise ValueError("P556_BOUNDED_EVENT_REPLAY")
    receipts: list[SimEventReceipt] = []
    chain: list[str] = []
    seen: set[str] = set()
    inventory: dict[tuple[str, datetime], MarketBar] = {}
    for packet, scenarios in events:
        receipt = compute_sim_event_in_mode(MfxMode.VALIDATION, packet, scenarios).candidate
        features = receipt.suite.features
        if features.event_id in seen:
            raise ValueError("P556_EVENT_ID_REUSED")
        if receipts:
            _extend_event_inventory(receipts[-1].suite.features, features, inventory)
        else:
            inventory.update((_slot(bar), bar) for bar in features.bars)
        seen.add(features.event_id)
        prior = chain[-1] if chain else "GENESIS"
        chain.append(_fingerprint(("MFX:SIM:EVENT:REPLAY:V1", prior, receipt.receipt_sha256)))
        receipts.append(receipt)
    return SimEventReplay(tuple(receipts), tuple(chain))
