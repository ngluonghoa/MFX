"""Offline SIM cross-timeframe price and availability witnesses; no native source admission."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from forex_trading.market_data import MarketBar, Timeframe
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p527_sim_catalog_suite import _fingerprint, _market_bars
from mfx_research.p547_sim_common_event import SimEventPacket, compute_sim_event_features
from mfx_research.p557_sim_event_windows import _SPAN, _grid, select_event_window
from mfx_research.p567_sim_event_adapters import derive_event_scenario
from mfx_research.p577_derived_event_history import (
    DerivedRecipeEvent, DerivedEventEvidence, _canonical_recipes, compute_derived_event_evidence, replay_derived_events,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode


@dataclass(frozen=True, slots=True)
class SimAggregateWitness:
    child: Timeframe
    target: Timeframe
    start: datetime
    end: datetime
    child_count: int
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    available_at: datetime
    child_sha256: str
    action: str = "NO_SIGNAL"
    source_admitted: bool = False


def _fold_rows(rows: tuple[MarketBar, ...], target: Timeframe) -> SimAggregateWitness:
    first, last = rows[0], rows[-1]
    return SimAggregateWitness(
        first.key.timeframe, target, first.key.bar_start_utc, last.key.bar_end_utc,
        len(rows), first.open, max(b.high for b in rows), min(b.low for b in rows), last.close,
        max(max(b.first_known_utc, b.observation.retrieved_at_utc) for b in rows),
        _fingerprint(("MFX:SIM:AGGREGATE:CHILDREN:V1", rows)),
    )


def aggregate_m15_event_window(packet: SimEventPacket, target: Timeframe, start: datetime,
                               asof: datetime) -> SimAggregateWitness:
    if type(target) is not Timeframe or target not in (Timeframe.H1, Timeframe.H4, Timeframe.D1):
        raise ValueError("P587_SUPPORTED_TARGET")
    return aggregate_event_window(packet, Timeframe.M15, target, start, asof)


@dataclass(frozen=True, slots=True)
class SimParentComparison:
    witness: SimAggregateWitness = field(repr=False)
    parent_sha256: str | None
    status: str
    action: str = "NO_SIGNAL"
    native_source_verified: bool = False


def _compare_parent(packet: SimEventPacket, witness: SimAggregateWitness,
                     asof: datetime) -> SimParentComparison:
    features = compute_sim_event_features(packet)
    parent = next((b for b in features.bars if b.key.timeframe is witness.target
                   and b.key.bar_start_utc == witness.start), None)
    if parent is None:
        return SimParentComparison(witness, None, "MISSING_PARENT")
    digest = _fingerprint(parent)
    if max(parent.first_known_utc, parent.observation.retrieved_at_utc) > asof:
        return SimParentComparison(witness, digest, "PARENT_NOT_KNOWN_AT_ASOF")
    if (parent.open, parent.high, parent.low, parent.close) != (
            witness.open, witness.high, witness.low, witness.close):
        return SimParentComparison(witness, digest, "PRICE_MISMATCH")
    if parent.first_known_utc < witness.available_at:
        return SimParentComparison(witness, digest, "PARENT_PRECEDES_CHILD_AVAILABILITY")
    return SimParentComparison(witness, digest, "MATCH")


def compare_m15_event_parent(packet: SimEventPacket, target: Timeframe, start: datetime,
                             asof: datetime) -> SimParentComparison:
    return _compare_parent(packet, aggregate_m15_event_window(packet, target, start, asof), asof)


_AGGREGATION_EDGES = frozenset((
    (Timeframe.M15, Timeframe.H1), (Timeframe.M15, Timeframe.H4), (Timeframe.M15, Timeframe.D1),
    (Timeframe.H1, Timeframe.H4), (Timeframe.H1, Timeframe.D1), (Timeframe.H4, Timeframe.D1),
))


def aggregate_event_window(packet: SimEventPacket, child: Timeframe, target: Timeframe,
                           start: datetime, asof: datetime) -> SimAggregateWitness:
    if (type(child) is not Timeframe or type(target) is not Timeframe
            or (child, target) not in _AGGREGATION_EDGES):
        raise ValueError("P589_SUPPORTED_AGGREGATION_EDGE")
    _grid(start, _SPAN[target])
    rows = select_event_window(packet, child, start, start+_SPAN[target], asof)
    return _fold_rows(rows, target)


@dataclass(frozen=True, slots=True)
class SimHierarchyWitness:
    direct: SimParentComparison = field(repr=False)
    intermediate: tuple[SimParentComparison, ...] = field(repr=False)
    hierarchical: SimParentComparison = field(repr=False)
    consistent: bool
    native_source_verified: bool = False


def compare_event_hierarchy(packet: SimEventPacket, target: Timeframe, start: datetime,
                            asof: datetime) -> SimHierarchyWitness:
    if type(target) is not Timeframe or target not in (Timeframe.H4, Timeframe.D1):
        raise ValueError("P590_HIERARCHICAL_TARGET")
    middle = Timeframe.H1 if target is Timeframe.H4 else Timeframe.H4
    direct = compare_m15_event_parent(packet, target, start, asof)
    checks = tuple(compare_m15_event_parent(packet, middle, start+i*_SPAN[middle], asof)
                   for i in range(_SPAN[target]//_SPAN[middle]))
    hierarchy = _compare_parent(packet, aggregate_event_window(packet, middle, target, start, asof), asof)
    return SimHierarchyWitness(direct, checks, hierarchy,
                               all(c.status == "MATCH" for c in (direct, *checks, hierarchy)))


@dataclass(frozen=True, slots=True)
class SimAggregateWindowAudit:
    target: Timeframe
    start: datetime
    status: str
    comparison: SimParentComparison | None = field(default=None, repr=False)


def audit_m15_parent_window(packet: SimEventPacket, target: Timeframe, start: datetime,
                            asof: datetime) -> SimAggregateWindowAudit:
    try:
        comparison = compare_m15_event_parent(packet, target, start, asof)
    except ValueError as exc:
        reason = str(exc)
        if reason == "P557_MISSING_WINDOW_SLOT":
            return SimAggregateWindowAudit(target, start, "MISSING_CHILD_SLOT")
        if reason.startswith("P019_FUTURE_KNOWN_OR_RETRIEVED_PRICE_DATA"):
            return SimAggregateWindowAudit(target, start, "CHILD_NOT_KNOWN_AT_ASOF")
        raise
    return SimAggregateWindowAudit(target, start, comparison.status, comparison)


@dataclass(frozen=True, slots=True)
class SimAggregationPlan:
    targets: tuple[Timeframe, ...]
    start: datetime
    end: datetime

    def __post_init__(self) -> None:
        if (type(self.targets) is not tuple or not 1 <= len(self.targets) <= 3
                or any(type(tf) is not Timeframe or tf not in (Timeframe.H1, Timeframe.H4, Timeframe.D1)
                       for tf in self.targets)
                or tuple(sorted(set(self.targets), key=lambda tf: tf.value)) != self.targets):
            raise ValueError("P592_EXACT_CANONICAL_TARGETS")
        for tf in self.targets:
            _grid(self.start, _SPAN[tf])
            _grid(self.end, _SPAN[tf])
        if self.end <= self.start or sum((self.end-self.start)//_SPAN[tf] for tf in self.targets)>128:
            raise ValueError("P592_BOUNDED_PLAN")


def audit_aggregation_plan(packet: SimEventPacket, plan: SimAggregationPlan,
                           asof: datetime) -> tuple[SimAggregateWindowAudit, ...]:
    if type(plan) is not SimAggregationPlan:
        raise TypeError("P592_EXACT_AGGREGATION_PLAN")
    return tuple(audit_m15_parent_window(packet, tf, plan.start+i*_SPAN[tf], asof)
                 for tf in plan.targets for i in range((plan.end-plan.start)//_SPAN[tf]))


def require_aggregation_plan(packet: SimEventPacket, plan: SimAggregationPlan,
                              asof: datetime) -> tuple[SimAggregateWindowAudit, ...]:
    results = audit_aggregation_plan(packet, plan, asof)
    if any(r.status != "MATCH" for r in results):
        raise ValueError("P592_AGGREGATION_PLAN_NOT_COMPLETE")
    return results


@dataclass(frozen=True, slots=True)
class SimRecipeAggregateCoverage:
    event_sha256: str
    windows: tuple[SimAggregateWindowAudit, ...] = field(repr=False)
    required_count: int
    matched_count: int
    native_source_verified: bool = False


def audit_recipe_aggregation(event: DerivedRecipeEvent) -> SimRecipeAggregateCoverage:
    """Cover exactly the higher-timeframe candles actually consumed by derived recipes."""
    recipes = _canonical_recipes(event)
    features = compute_sim_event_features(event.packet)
    scenarios = tuple(derive_event_scenario(event.packet, r) for r in recipes)
    keys = {(b.key.timeframe, b.key.bar_start_utc)
            for scenario in scenarios for b in _market_bars(scenario.args)
            if b.key.timeframe in (Timeframe.H1, Timeframe.H4, Timeframe.D1)}
    if not keys:
        raise ValueError("P593_NO_HIGHER_FRAME_RECIPE_INPUT")
    windows = tuple(audit_m15_parent_window(event.packet, tf, start, event.packet.decision)
                    for tf, start in sorted(keys, key=lambda x: (x[0].value, x[1])))
    return SimRecipeAggregateCoverage(features.input_sha256, windows, len(windows),
                                      sum(w.status == "MATCH" for w in windows))


@dataclass(frozen=True, slots=True)
class AggregateCheckedDerivedEvent:
    coverage: SimRecipeAggregateCoverage = field(repr=False)
    evidence: DerivedEventEvidence = field(repr=False)
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def _checked_evidence(coverage: SimRecipeAggregateCoverage,
                      evidence: DerivedEventEvidence) -> AggregateCheckedDerivedEvent:
    if coverage.required_count != coverage.matched_count:
        raise ValueError("P594_RECIPE_AGGREGATE_COVERAGE_FAILED")
    if coverage.event_sha256 != evidence.candidate.suite.features.input_sha256:
        raise ValueError("P594_EVENT_AGGREGATE_IDENTITY")
    digest = _fingerprint(("MFX:SIM:AGGREGATE:DERIVED:V1", coverage, evidence.evidence_sha256))
    return AggregateCheckedDerivedEvent(coverage, evidence, digest)


def compute_aggregate_checked_derived_event(mode: MfxMode,
                                             event: DerivedRecipeEvent) -> AggregateCheckedDerivedEvent:
    require_candidate_mode(mode)
    coverage = audit_recipe_aggregation(event)
    if coverage.required_count != coverage.matched_count:
        raise ValueError("P594_RECIPE_AGGREGATE_COVERAGE_FAILED")
    return _checked_evidence(coverage, compute_derived_event_evidence(mode, event))


def verify_aggregate_checked_derived_event(receipt: object,
                                            event: DerivedRecipeEvent) -> AggregateCheckedDerivedEvent:
    expected = compute_aggregate_checked_derived_event(MfxMode.VALIDATION, event)
    if not _same_typed_receipt(receipt, expected):
        raise ValueError("P595_EXACT_AGGREGATE_RECEIPT_REBUILD")
    return expected


@dataclass(frozen=True, slots=True)
class AggregateCheckedReplay:
    receipts: tuple[AggregateCheckedDerivedEvent, ...] = field(repr=False)
    prefix_sha256: tuple[str, ...]
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def replay_aggregate_checked_events(events: tuple[DerivedRecipeEvent, ...]) -> AggregateCheckedReplay:
    causal = replay_derived_events(events)
    receipts = tuple(_checked_evidence(audit_recipe_aggregation(event), evidence)
                     for event, evidence in zip(events, causal.events))
    prefix: list[str] = []
    for receipt, common in zip(receipts, causal.prefix_sha256):
        previous = prefix[-1] if prefix else "GENESIS"
        prefix.append(_fingerprint(("MFX:SIM:AGGREGATE:REPLAY:V1", previous, common, receipt.receipt_sha256)))
    return AggregateCheckedReplay(receipts, tuple(prefix))
