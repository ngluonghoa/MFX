"""Explicit causal clock translation for reusable SIM archive recipes; no live authority."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta

from forex_trading.market_data import Timeframe
from mfx_research.p557_sim_event_windows import EventPivotPlan, EventTriggerPlan, _grid, _SPAN
from mfx_research.p567_sim_event_adapters import EventPullbackPlan, EventFalseBreakPlan, SimEventRecipe
from mfx_research.p577_derived_event_history import DerivedCoverageProfile, DerivedRecipeEvent, derived_event_policy_identity, _canonical_recipes
from mfx_research.p607_sim_m5_source import (SimM5Source, project_m5_to_m15,
    SimSixFrameRecipeEvent, SimSixFrameReplay, replay_six_frame_events)
from mfx_research.p617_sim_auto_parent_plan import SimAutomaticSixFrameReceipt
from mfx_research.unified_modes import MfxMode
from mfx_research.p627_sim_m5_archive_replay import SimArchiveRecipeCase, SimArchiveWindow, slice_sim_m5_archive
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt

_M15 = timedelta(minutes=15)


def _plan_clocks(plan: object) -> tuple[datetime, ...]:
    if type(plan) is datetime:
        return (plan,plan+timedelta(minutes=45))
    if type(plan) is EventPullbackPlan:
        return (plan.cutoff,plan.cutoff+timedelta(minutes=30))
    if type(plan) is EventPivotPlan:
        return (plan.cutoff,plan.trigger_end)
    if type(plan) is EventTriggerPlan:
        return (plan.cutoff,plan.trigger_end,plan.confirm_h1_end,plan.confirm_h4_end,plan.confirm_d1_end)
    if type(plan) is EventFalseBreakPlan:
        return (*_plan_clocks(plan.pivot),*_plan_clocks(plan.trigger))
    raise TypeError("P637_EXACT_RECIPE_CLOCK_PLAN")


def _shift_plan(plan: object, delta: timedelta) -> object:
    if type(plan) is datetime:
        _grid(plan,_SPAN[Timeframe.H1])
        result = plan+delta
        _grid(result,_SPAN[Timeframe.H1])
        return result
    if type(plan) is EventPullbackPlan:
        return replace(plan,cutoff=plan.cutoff+delta)
    if type(plan) is EventPivotPlan:
        return replace(plan,cutoff=plan.cutoff+delta,trigger_end=plan.trigger_end+delta)
    if type(plan) is EventTriggerPlan:
        return replace(plan,cutoff=plan.cutoff+delta,trigger_end=plan.trigger_end+delta,
                       confirm_h1_end=plan.confirm_h1_end+delta,confirm_h4_end=plan.confirm_h4_end+delta,
                       confirm_d1_end=plan.confirm_d1_end+delta)
    if type(plan) is EventFalseBreakPlan:
        return replace(plan,pivot=_shift_plan(plan.pivot,delta),trigger=_shift_plan(plan.trigger,delta))
    raise TypeError("P637_EXACT_RECIPE_CLOCK_PLAN")


def translate_recipe_clock(plan: object, anchor: datetime, decision: datetime) -> object:
    """Retain all structural counts and translate only explicit clock boundaries."""
    _grid(anchor,_M15)
    _grid(decision,_M15)
    if decision < anchor or max(_plan_clocks(plan)) > anchor:
        raise ValueError("P637_CAUSAL_CLOCK_TRANSLATION")
    result = _shift_plan(plan,decision-anchor)
    if max(_plan_clocks(result)) > decision:
        raise ValueError("P637_TRANSLATED_FUTURE_CLOCK")
    return result


@dataclass(frozen=True, slots=True)
class SimRollingRecipeTemplate:
    anchor: SimArchiveRecipeCase = field(repr=False)
    profile: DerivedCoverageProfile
    policy_sha256: str
    template_sha256: str


def seal_rolling_recipe_template(archive: SimM5Source, anchor: SimArchiveRecipeCase,
                                 profile: DerivedCoverageProfile) -> SimRollingRecipeTemplate:
    if type(anchor) is not SimArchiveRecipeCase or type(profile) is not DerivedCoverageProfile:
        raise TypeError("P638_EXACT_TEMPLATE")
    source = slice_sim_m5_archive(archive,anchor.window)
    view = DerivedRecipeEvent(project_m5_to_m15(source,anchor.window.projection),anchor.recipes)
    recipes = _canonical_recipes(view)
    if tuple(r.pair_id for r in recipes) != profile.required_pairs:
        raise ValueError("P638_EXACT_TEMPLATE_PROFILE")
    for recipe in recipes:
        translate_recipe_clock(recipe.plan,anchor.window.decision,anchor.window.decision)
    canonical = replace(anchor,recipes=recipes)
    policy = derived_event_policy_identity(view)
    digest = _fingerprint(("MFX:SIM:ROLLING:TEMPLATE:V1",canonical,profile,policy))
    return SimRollingRecipeTemplate(canonical,profile,policy,digest)


@dataclass(frozen=True, slots=True)
class SimRollingPoint:
    """Explicit event quote and economic terms; do not move old positions or prices in time."""
    window: SimArchiveWindow
    terms: tuple[tuple[str, tuple[object, ...]], ...] = field(repr=False)

    def __post_init__(self) -> None:
        if type(self.window) is not SimArchiveWindow or type(self.terms) is not tuple:
            raise TypeError("P639_EXACT_ROLLING_POINT")
        if any(type(row) is not tuple or len(row)!=2 or type(row[0]) is not str
               or type(row[1]) is not tuple for row in self.terms):
            raise TypeError("P639_EXACT_POINT_TERMS")
        pairs = tuple(row[0] for row in self.terms)
        if tuple(sorted(set(pairs))) != pairs:
            raise ValueError("P639_CANONICAL_DISTINCT_POINT_TERMS")


def point_from_archive_case(case: SimArchiveRecipeCase) -> SimRollingPoint:
    if type(case) is not SimArchiveRecipeCase:
        raise TypeError("P639_EXACT_ARCHIVE_CASE")
    return SimRollingPoint(case.window,tuple(sorted((r.pair_id,r.terms) for r in case.recipes)))


def _verify_template(archive: SimM5Source, template: SimRollingRecipeTemplate) -> SimRollingRecipeTemplate:
    if type(template) is not SimRollingRecipeTemplate:
        raise TypeError("P640_EXACT_ROLLING_TEMPLATE")
    expected = seal_rolling_recipe_template(archive,template.anchor,template.profile)
    if not _same_typed_receipt(template,expected):
        raise ValueError("P640_EXACT_TEMPLATE_REBUILD")
    return expected


def _compile_point(template: SimRollingRecipeTemplate, point: SimRollingPoint) -> SimArchiveRecipeCase:
    if type(point) is not SimRollingPoint:
        raise TypeError("P640_EXACT_ROLLING_POINT")
    if tuple(pair for pair,_ in point.terms) != template.profile.required_pairs:
        raise ValueError("P640_POINT_TERMS_COVERAGE")
    anchor = template.anchor.window.decision
    terms = dict(point.terms)
    recipes = tuple(replace(recipe,plan=translate_recipe_clock(recipe.plan,anchor,point.window.decision),
                            terms=terms[recipe.pair_id]) for recipe in template.anchor.recipes)
    return SimArchiveRecipeCase(point.window,recipes)


def compile_rolling_case(archive: SimM5Source, template: SimRollingRecipeTemplate,
                          point: SimRollingPoint) -> SimArchiveRecipeCase:
    verified = _verify_template(archive,template)
    case = _compile_point(verified,point)
    source = slice_sim_m5_archive(archive,case.window)
    view = DerivedRecipeEvent(project_m5_to_m15(source,case.window.projection),case.recipes)
    if derived_event_policy_identity(view) != verified.policy_sha256:
        raise ValueError("P640_ROLLING_POLICY_DRIFT")
    return case


def compile_rolling_schedule(archive: SimM5Source, template: SimRollingRecipeTemplate,
                             points: tuple[SimRollingPoint, ...]) -> tuple[SimArchiveRecipeCase, ...]:
    from mfx_research.p627_sim_m5_archive_replay import materialize_archive_schedule
    verified = _verify_template(archive,template)
    if type(points) is not tuple or not 1 <= len(points) <= 64:
        raise ValueError("P641_BOUNDED_ROLLING_SCHEDULE")
    if any(type(point) is not SimRollingPoint for point in points):
        raise TypeError("P641_EXACT_ROLLING_POINTS")
    cases = tuple(_compile_point(verified,point) for point in points)
    slices = materialize_archive_schedule(archive,tuple(c.window for c in cases))
    for source,case in zip(slices,cases):
        view = DerivedRecipeEvent(project_m5_to_m15(source,case.window.projection),case.recipes)
        if derived_event_policy_identity(view) != verified.policy_sha256:
            raise ValueError("P641_ROLLING_POLICY_DRIFT")
    return cases


@dataclass(frozen=True, slots=True)
class SimRollingArchiveReplay:
    """Minimal detector receipts plus an independently replayed full causal inventory."""
    archive_sha256: str
    policy_sha256: str
    events: tuple[SimAutomaticSixFrameReceipt, ...] = field(repr=False)
    inventory_replay: SimSixFrameReplay = field(repr=False)
    prefix_sha256: tuple[str, ...]
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def _replay_rolling_archive(archive: SimM5Source, cases: tuple[SimArchiveRecipeCase, ...],
                            profile: DerivedCoverageProfile, policy: str) -> SimRollingArchiveReplay:
    from mfx_research.p627_sim_m5_archive_replay import compute_archive_case, materialize_archive_schedule, _seal_archive
    sources = materialize_archive_schedule(archive,tuple(c.window for c in cases))
    events = tuple(compute_archive_case(MfxMode.VALIDATION,archive,c,profile) for c in cases)
    # A moving minimal HTF demand may introduce already-known parents. The
    # full parent inventory is derived at EACH original event, not backfilled.
    witness_events = tuple(SimSixFrameRecipeEvent(source,c.window.projection,e.plan_audit.full,c.recipes)
                           for source,c,e in zip(sources,cases,events))
    inventory = replay_six_frame_events(witness_events)
    prefix: list[str] = []
    for case,event,full,link in zip(cases,events,inventory.receipts,inventory.prefix_sha256):
        minimal = event.computed.computed.derived.evidence.candidate
        witness = full.computed.derived.evidence.candidate
        if not _same_typed_receipt(tuple(f.case for f in minimal.suite.families),
                                   tuple(f.case for f in witness.suite.families)):
            raise ValueError("P642_ROLLING_FULL_INVENTORY_DETECTOR_DRIFT")
        prior = prefix[-1] if prefix else "GENESIS"
        prefix.append(_fingerprint(("MFX:SIM:ROLLING:ARCHIVE:EVENT:V1",prior,profile,policy,
                                    case.window,link,event.receipt_sha256)))
    archive_sha = _seal_archive(archive).source_sha256
    digest = _fingerprint(("MFX:SIM:ROLLING:ARCHIVE:V1",archive_sha,profile,policy,tuple(prefix)))
    return SimRollingArchiveReplay(archive_sha,policy,events,inventory,tuple(prefix),digest)


@dataclass(frozen=True, slots=True)
class SimRollingReplayReceipt:
    template_sha256: str
    points_sha256: str
    archive_replay: SimRollingArchiveReplay = field(repr=False)
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def replay_rolling_schedule(archive: SimM5Source, template: SimRollingRecipeTemplate,
                            points: tuple[SimRollingPoint, ...]) -> SimRollingReplayReceipt:
    cases = compile_rolling_schedule(archive,template,points)
    replay = _replay_rolling_archive(archive,cases,template.profile,template.policy_sha256)
    if replay.policy_sha256 != template.policy_sha256:
        raise ValueError("P642_EXACT_ROLLING_POLICY")
    point_digest = _fingerprint(("MFX:SIM:ROLLING:POINTS:V1",points))
    digest = _fingerprint(("MFX:SIM:ROLLING:REPLAY:V1",template.template_sha256,
                           point_digest,replay.receipt_sha256))
    return SimRollingReplayReceipt(template.template_sha256,point_digest,replay,digest)


def verify_rolling_replay(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                          points: tuple[SimRollingPoint, ...]) -> SimRollingReplayReceipt:
    expected = replay_rolling_schedule(archive,template,points)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P643_EXACT_ROLLING_REPLAY_REBUILD")
    return expected


def append_rolling_replay(previous: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                          known: tuple[SimRollingPoint, ...], extended_archive: SimM5Source,
                          extension: tuple[SimRollingPoint, ...]) -> SimRollingReplayReceipt:
    from mfx_research.p627_sim_m5_archive_replay import _require_archive_extension, _seal_archive
    verified = verify_rolling_replay(previous,archive,template,known)
    if type(extension) is not tuple or not extension or len(known)+len(extension)>64:
        raise ValueError("P644_BOUNDED_NONEMPTY_EXTENSION")
    old_cases = compile_rolling_schedule(archive,template,known)
    all_points = known+extension
    new_cases = compile_rolling_schedule(extended_archive,template,all_points)
    if not _same_typed_receipt(new_cases[:len(known)],old_cases):
        raise ValueError("P644_COMPILED_CASE_PREFIX")
    _require_archive_extension(_seal_archive(archive),_seal_archive(extended_archive))
    replay = _replay_rolling_archive(extended_archive,new_cases,template.profile,template.policy_sha256)
    count = len(known)
    if (not _same_typed_receipt(replay.events[:count],verified.archive_replay.events)
            or replay.prefix_sha256[:count] != verified.archive_replay.prefix_sha256
            or replay.inventory_replay.prefix_sha256[:count] != verified.archive_replay.inventory_replay.prefix_sha256):
        raise ValueError("P644_VERIFIED_ROLLING_PREFIX_CHANGED")
    point_digest = _fingerprint(("MFX:SIM:ROLLING:POINTS:V1",all_points))
    digest = _fingerprint(("MFX:SIM:ROLLING:REPLAY:V1",template.template_sha256,
                           point_digest,replay.receipt_sha256))
    return SimRollingReplayReceipt(template.template_sha256,point_digest,replay,digest)


@dataclass(frozen=True, slots=True)
class RollingLabelTransition:
    from_event: str
    to_event: str
    from_decision: datetime
    to_decision: datetime
    label: str
    role: str
    before: str
    after: str


def rolling_label_transitions(archive: SimM5Source, template: SimRollingRecipeTemplate,
                              points: tuple[SimRollingPoint, ...]) -> tuple[RollingLabelTransition, ...]:
    from mfx_research.p577_derived_event_history import _label_states
    receipt = replay_rolling_schedule(archive,template,points)
    states = tuple(_label_states(event.computed.computed.derived.evidence)
                   for event in receipt.archive_replay.events)
    return tuple(RollingLabelTransition(a.window.event_id,b.window.event_id,
                       a.window.decision,b.window.decision,x.label,x.role,x.state,y.state)
                 for a,b,left,right in zip(points,points[1:],states,states[1:])
                 for x,y in zip(left,right))


@dataclass(frozen=True, slots=True)
class RollingTransitionTotal:
    label: str
    role: str
    observed_to_observed: int
    observed_to_absent: int
    absent_to_observed: int
    absent_to_absent: int
    unevaluated: int


def summarize_rolling_transitions(archive: SimM5Source, template: SimRollingRecipeTemplate,
                                  points: tuple[SimRollingPoint, ...]) -> tuple[RollingTransitionTotal, ...]:
    """A count of adjacent SIM observations, not entries, exits, or profit."""
    from mfx_research.p577_derived_event_history import _label_states
    receipt = replay_rolling_schedule(archive,template,points)
    states = tuple(_label_states(event.computed.computed.derived.evidence)
                   for event in receipt.archive_replay.events)
    totals = []
    for index,first in enumerate(states[0]):
        adjacent = tuple((a[index].state,b[index].state) for a,b in zip(states,states[1:]))
        totals.append(RollingTransitionTotal(first.label,first.role,
                       adjacent.count(("OBSERVED","OBSERVED")),
                       adjacent.count(("OBSERVED","NOT_OBSERVED")),
                       adjacent.count(("NOT_OBSERVED","OBSERVED")),
                       adjacent.count(("NOT_OBSERVED","NOT_OBSERVED")),
                       sum("UNEVALUATED" in pair for pair in adjacent)))
    return tuple(totals)
