"""Derive coherent SIM parent plans from actual detector input demands."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime

from forex_trading.market_data import Timeframe
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p030_approved_nonentry_design import read_22_zone_design_manifest
from mfx_research.p527_sim_catalog_suite import _fingerprint, _market_bars, _ENTRY, _NONENTRY
from mfx_research.p547_sim_common_event import SimEventPacket
from mfx_research.p567_sim_event_adapters import SimEventRecipe, derive_event_scenario
from mfx_research.p577_derived_event_history import (
    DerivedRecipeEvent, _canonical_recipes, DerivedCoverageProfile, require_derived_coverage,
    derived_event_policy_identity,
)
from mfx_research.p607_sim_m5_source import (
    SimM5Source, SimM5ProjectionPlan, SimSixFrameRecipeEvent, SimSixFrameReceipt,
    project_m5_to_m15, compute_six_frame_event,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode
from mfx_research.p557_sim_event_windows import _EPOCH, _SPAN
from mfx_research.p597_sim_coherent_event import SimParentBuildPlan, SimParentWindow, seal_m15_event, build_coherent_sim_event, SimSourceRecipeEvent, SimSourceDerivedReceipt, compute_source_derived_event, replay_source_derived_events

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


@dataclass(frozen=True, slots=True)
class SimFamilyParentDemand:
    pair_id: str
    case_id: str
    slots: tuple[tuple[Timeframe, datetime], ...]
    scenario_sha256: str


def inspect_family_parent_demands(event: DerivedRecipeEvent) -> tuple[SimFamilyParentDemand, ...]:
    """Compute required parent slots from actual fixed detector adapters, not guessed counts."""
    result: list[SimFamilyParentDemand] = []
    for recipe in _canonical_recipes(event):
        scenario = derive_event_scenario(event.packet, recipe)
        slots = {(b.key.timeframe,b.key.bar_start_utc) for b in _market_bars(scenario.args)
                 if b.key.timeframe in _PARENT_FRAMES}
        if not slots:
            raise ValueError("P618_NO_ACTUAL_PARENT_INPUT")
        result.append(SimFamilyParentDemand(recipe.pair_id,recipe.case_id,
                      tuple(sorted(slots,key=lambda x:(x[0].value,x[1]))),_fingerprint(scenario)))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SimParentPlanAudit:
    source_sha256: str
    full: SimParentBuildPlan
    minimal: SimParentBuildPlan
    demands: tuple[SimFamilyParentDemand, ...]
    required_count: int
    materialized_count: int
    unconsumed_count: int
    receipt_sha256: str


def _minimal_parent_plan(demands: tuple[SimFamilyParentDemand, ...]) -> tuple[SimParentBuildPlan,int]:
    slots = {slot for demand in demands for slot in demand.slots}
    windows: list[SimParentWindow] = []
    for tf in _PARENT_FRAMES:
        starts = sorted(start for frame,start in slots if frame is tf)
        if starts:
            windows.append(SimParentWindow(tf,starts[0],starts[-1]+_SPAN[tf]))
    return SimParentBuildPlan(tuple(windows)),len(slots)


def audit_automatic_parent_plan(source: SimEventPacket,
                                recipes: tuple[SimEventRecipe, ...]) -> SimParentPlanAudit:
    full = plan_all_complete_parents(source)
    built = build_coherent_sim_event(source,full)
    demands = inspect_family_parent_demands(DerivedRecipeEvent(built.packet,recipes))
    minimal,required = _minimal_parent_plan(demands)
    materialized = sum(w.count for w in minimal.windows)
    digest = _fingerprint(("MFX:SIM:AUTO:PARENT:V1",built.source_sha256,full,minimal,demands))
    return SimParentPlanAudit(built.source_sha256,full,minimal,demands,required,materialized,
                              materialized-required,digest)


def compile_automatic_source_event(source: SimEventPacket, recipes: tuple[SimEventRecipe, ...]
                                    ) -> tuple[SimParentPlanAudit, SimSourceRecipeEvent]:
    audit = audit_automatic_parent_plan(source,recipes)
    built = build_coherent_sim_event(source,audit.minimal)
    actual = inspect_family_parent_demands(DerivedRecipeEvent(built.packet,recipes))
    if actual != audit.demands:
        raise ValueError("P620_AUTOMATIC_PLAN_CHANGED_DETECTOR_INPUT")
    return audit, SimSourceRecipeEvent(source,audit.minimal,
                                       _canonical_recipes(DerivedRecipeEvent(built.packet,recipes)))


@dataclass(frozen=True, slots=True)
class SimAutomaticSourceReceipt:
    plan_audit: SimParentPlanAudit
    computed: SimSourceDerivedReceipt = field(repr=False)
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def _auto_receipt(audit: SimParentPlanAudit, result: SimSourceDerivedReceipt) -> SimAutomaticSourceReceipt:
    digest = _fingerprint(("MFX:SIM:AUTO:SOURCE:V1",audit.receipt_sha256,result.receipt_sha256))
    return SimAutomaticSourceReceipt(audit,result,digest)


def compute_automatic_source_event(mode: MfxMode, source: SimEventPacket,
                                    recipes: tuple[SimEventRecipe, ...]) -> SimAutomaticSourceReceipt:
    require_candidate_mode(mode)
    audit, event = compile_automatic_source_event(source,recipes)
    return _auto_receipt(audit,compute_source_derived_event(mode,event))


def _six_frame_reference_plan(audit: SimParentPlanAudit) -> SimParentBuildPlan:
    available = {w.target:w for w in audit.full.windows}
    minimal = {w.target:w for w in audit.minimal.windows}
    if set(available) != set(_PARENT_FRAMES):
        raise ValueError("P622_COMPLETE_SIX_FRAME_SOURCE_REQUIRED")
    windows = tuple(minimal[tf] if tf in minimal else
                    SimParentWindow(tf,available[tf].end-_SPAN[tf],available[tf].end)
                    for tf in _PARENT_FRAMES)
    return SimParentBuildPlan(windows)


@dataclass(frozen=True, slots=True)
class SimAutomaticSixFrameReceipt:
    plan_audit: SimParentPlanAudit
    reference_only_slots: tuple[tuple[Timeframe,datetime], ...]
    computed: SimSixFrameReceipt = field(repr=False)
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def compute_automatic_six_frame_event(mode: MfxMode, source: SimM5Source,
                                       projection: SimM5ProjectionPlan,
                                       recipes: tuple[SimEventRecipe, ...]) -> SimAutomaticSixFrameReceipt:
    require_candidate_mode(mode)
    m15 = project_m5_to_m15(source,projection)
    audit, event = compile_automatic_source_event(m15,recipes)
    plan = _six_frame_reference_plan(audit)
    demanded = {w.target for w in audit.minimal.windows}
    reference_only = tuple((w.target,w.start) for w in plan.windows if w.target not in demanded)
    computed = compute_six_frame_event(mode,SimSixFrameRecipeEvent(source,projection,plan,event.recipes))
    digest = _fingerprint(("MFX:SIM:AUTO:SIX:V1",audit.receipt_sha256,reference_only,computed.receipt_sha256))
    return SimAutomaticSixFrameReceipt(audit,reference_only,computed,digest)


def compute_full_catalog_automatic_event(mode: MfxMode, source: SimEventPacket,
                                         recipes: tuple[SimEventRecipe, ...]) -> SimAutomaticSourceReceipt:
    """All eleven families must execute on one event; observation is not approval."""
    require_candidate_mode(mode)
    profile = DerivedCoverageProfile(tuple(sorted(set(_ENTRY)|set(_NONENTRY))))
    require_derived_coverage(DerivedRecipeEvent(source,recipes),profile)
    result = compute_automatic_source_event(mode,source,recipes)
    projection = result.computed.derived.evidence.candidate.projection
    expected = {z.label for z in read_22_zone_design_manifest().zones}
    if (projection.unevaluated_pairs or projection.evaluated_pairs != profile.required_pairs
            or len(projection.labels) != len(expected) or {r.label for r in projection.labels} != expected):
        raise ValueError("P623_FULL_CATALOG_PROJECTION_MISMATCH")
    return result


def verify_automatic_source_event(receipt: object, source: SimEventPacket,
                                  recipes: tuple[SimEventRecipe, ...]) -> SimAutomaticSourceReceipt:
    expected = compute_automatic_source_event(MfxMode.VALIDATION,source,recipes)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P624_EXACT_AUTO_SOURCE_REBUILD")
    return expected


def verify_automatic_six_frame_event(receipt: object, source: SimM5Source,
                                     projection: SimM5ProjectionPlan,
                                     recipes: tuple[SimEventRecipe, ...]) -> SimAutomaticSixFrameReceipt:
    expected = compute_automatic_six_frame_event(MfxMode.VALIDATION,source,projection,recipes)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P624_EXACT_AUTO_SIX_REBUILD")
    return expected


@dataclass(frozen=True, slots=True)
class SimAutomaticSourceEvent:
    source: SimEventPacket = field(repr=False)
    recipes: tuple[SimEventRecipe, ...] = field(repr=False)


@dataclass(frozen=True, slots=True)
class SimAutomaticProfiledReplay:
    profile: DerivedCoverageProfile
    policy_sha256: str
    receipts: tuple[SimAutomaticSourceReceipt, ...] = field(repr=False)
    prefix_sha256: tuple[str, ...]
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def _profiled_auto_inputs(events: tuple[SimAutomaticSourceEvent, ...], profile: DerivedCoverageProfile
                           ) -> tuple[tuple[DerivedRecipeEvent, ...],str]:
    if type(events) is not tuple or not 1 <= len(events) <= 64:
        raise ValueError("P625_BOUNDED_AUTO_REPLAY")
    if any(type(e) is not SimAutomaticSourceEvent for e in events):
        raise TypeError("P625_EXACT_AUTO_SOURCE_EVENT")
    views = tuple(DerivedRecipeEvent(e.source,e.recipes) for e in events)
    for view in views:
        require_derived_coverage(view,profile)
    policy = derived_event_policy_identity(views[0])
    if any(derived_event_policy_identity(v) != policy for v in views[1:]):
        raise ValueError("P625_AUTO_REPLAY_POLICY_DRIFT")
    return views,policy


def replay_automatic_source_events(events: tuple[SimAutomaticSourceEvent, ...],
                                   profile: DerivedCoverageProfile) -> SimAutomaticProfiledReplay:
    views,policy = _profiled_auto_inputs(events,profile)
    pairs = tuple(compile_automatic_source_event(v.packet,v.recipes) for v in views)
    replay = replay_source_derived_events(tuple(event for _,event in pairs))
    receipts = tuple(_auto_receipt(audit,r) for (audit,_),r in zip(pairs,replay.receipts))
    chain: list[str] = []
    for receipt,common in zip(receipts,replay.prefix_sha256):
        previous = chain[-1] if chain else "GENESIS"
        chain.append(_fingerprint(("MFX:SIM:AUTO:REPLAY:V1",profile,policy,previous,common,receipt.receipt_sha256)))
    return SimAutomaticProfiledReplay(profile,policy,receipts,tuple(chain))


def append_automatic_source_replay(previous: object, history: tuple[SimAutomaticSourceEvent, ...],
                                    appended: SimAutomaticSourceEvent, profile: DerivedCoverageProfile
                                    ) -> SimAutomaticProfiledReplay:
    expected = replay_automatic_source_events(history,profile)
    if not _same_typed_receipt(previous,expected):
        raise ValueError("P626_EXACT_PRIOR_AUTOMATIC_REPLAY")
    extended = replay_automatic_source_events((*history,appended),profile)
    n = len(history)
    if (not _same_typed_receipt(extended.receipts[:n],expected.receipts)
            or extended.prefix_sha256[:n] != expected.prefix_sha256):
        raise ValueError("P626_AUTOMATIC_REPLAY_PREFIX_DRIFT")
    return extended
