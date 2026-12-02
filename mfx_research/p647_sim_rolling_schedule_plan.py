"""Bounded offline rolling schedule planning; no live clock, quote or position synthesis."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from forex_trading.market_data import Timeframe
from mfx_research.p557_sim_event_windows import EventPivotPlan, EventTriggerPlan, _grid, _SPAN
from mfx_research.p567_sim_event_adapters import EventPullbackPlan, EventFalseBreakPlan, SimEventRecipe

_FAMILY_CLOCKS = {
    "E01": (EventTriggerPlan, Timeframe.D1), "E02": (EventPullbackPlan, Timeframe.M15),
    "E03": (datetime, Timeframe.H1), "E04": (EventPivotPlan, Timeframe.H1),
    "E05": (EventPivotPlan, Timeframe.H1), "E06": (EventTriggerPlan, Timeframe.H4),
    "E07": (EventTriggerPlan, Timeframe.D1), "E08": (EventFalseBreakPlan, Timeframe.H4),
    "P01": (EventTriggerPlan, Timeframe.D1), "P02": (EventPivotPlan, Timeframe.H1),
    "P03": (EventTriggerPlan, Timeframe.D1),
}


def family_clock_stride(recipe: SimEventRecipe) -> timedelta:
    """Minimum aligned translation of the actual family cutoff, not a scan frequency."""
    if type(recipe) is not SimEventRecipe or recipe.pair_id not in _FAMILY_CLOCKS:
        raise ValueError("P647_EXACT_FAMILY_RECIPE")
    shape, frame = _FAMILY_CLOCKS[recipe.pair_id]
    plan = recipe.plan
    if type(plan) is not shape:
        raise ValueError("P647_FAMILY_CLOCK_SHAPE")
    if type(plan) is EventFalseBreakPlan:
        cutoff = plan.pivot.cutoff
        if cutoff != plan.trigger.cutoff:
            raise ValueError("P647_FALSE_BREAK_CUTOFF_DRIFT")
    else:
        cutoff = plan if type(plan) is datetime else plan.cutoff
    _grid(cutoff,_SPAN[frame])
    return _SPAN[frame]


from mfx_research.p607_sim_m5_source import SimM5Source, SimM5ProjectionPlan
from mfx_research.p637_sim_rolling_recipe_schedule import SimRollingRecipeTemplate, _verify_template
from mfx_research.p527_sim_catalog_suite import _fingerprint


@dataclass(frozen=True, slots=True)
class SimRollingCadence:
    template_sha256: str
    anchor: datetime
    family_strides: tuple[tuple[str,timedelta], ...]
    minimum_stride: timedelta
    receipt_sha256: str


def compute_rolling_cadence(archive: SimM5Source, template: SimRollingRecipeTemplate) -> SimRollingCadence:
    verified = _verify_template(archive,template)
    strides = tuple((r.pair_id,family_clock_stride(r)) for r in verified.anchor.recipes)
    # All supported UTC synthetic grids divide D1. M30 projection must also align.
    minimum = max(timedelta(minutes=30),*(stride for _,stride in strides))
    if any(minimum % stride for _,stride in strides):
        raise ValueError("P648_INCOMPATIBLE_FAMILY_GRIDS")
    anchor = verified.anchor.window.decision
    digest = _fingerprint(("MFX:SIM:ROLLING:CADENCE:V1",verified.template_sha256,anchor,strides,minimum))
    return SimRollingCadence(verified.template_sha256,anchor,strides,minimum,digest)


from mfx_research.p627_sim_m5_archive_replay import SimArchiveWindow


@dataclass(frozen=True, slots=True)
class SimRollingWindowPlan:
    cadence: SimRollingCadence
    first_index: int
    stride: timedelta
    windows: tuple[SimArchiveWindow, ...]
    receipt_sha256: str


def plan_rolling_windows(archive: SimM5Source, template: SimRollingRecipeTemplate,
                         first_index: int, count: int, stride: timedelta) -> SimRollingWindowPlan:
    cadence = compute_rolling_cadence(archive,template)
    if type(first_index) is not int or first_index < 0 or type(count) is not int or not 1 <= count <= 64:
        raise ValueError("P649_BOUNDED_SCHEDULE_INDEX")
    if type(stride) is not timedelta or stride < cadence.minimum_stride or stride % cadence.minimum_stride:
        raise ValueError("P649_ALIGNED_SCHEDULE_STRIDE")
    anchor = template.anchor.window
    if first_index+count-1 > (archive.decision-anchor.decision)//stride:
        raise ValueError("P649_SCHEDULE_BEYOND_ARCHIVE")
    windows = []
    for index in range(first_index,first_index+count):
        delta = index*stride
        event_id = anchor.event_id if not index else (
            f"SIM:ROLL:{template.template_sha256[:16]}:{stride//timedelta(seconds=1)}:{index}")
        projection = SimM5ProjectionPlan(anchor.projection.start,anchor.projection.end+delta)
        windows.append(SimArchiveWindow(event_id,projection,anchor.decision+delta))
    if len({w.event_id for w in windows}) != len(windows):
        raise ValueError("P649_GENERATED_EVENT_ID_COLLISION")
    result = tuple(windows)
    digest = _fingerprint(("MFX:SIM:ROLLING:WINDOWS:V1",cadence,first_index,stride,result))
    return SimRollingWindowPlan(cadence,first_index,stride,result,digest)


from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p607_sim_m5_source import seal_sim_m5_source
from mfx_research.p627_sim_m5_archive_replay import materialize_archive_schedule


def _verify_window_plan(archive: SimM5Source, template: SimRollingRecipeTemplate,
                        plan: SimRollingWindowPlan) -> SimRollingWindowPlan:
    if type(plan) is not SimRollingWindowPlan:
        raise TypeError("P650_EXACT_WINDOW_PLAN")
    expected = plan_rolling_windows(archive,template,plan.first_index,len(plan.windows),plan.stride)
    if not _same_typed_receipt(plan,expected):
        raise ValueError("P650_EXACT_PLAN_REBUILD")
    return expected


@dataclass(frozen=True, slots=True)
class SimPlannedWindowEvidence:
    event_id: str
    decision: datetime
    m5_count: int
    known_at: datetime
    source_sha256: str


@dataclass(frozen=True, slots=True)
class SimRollingWindowAudit:
    plan_sha256: str
    windows: tuple[SimPlannedWindowEvidence, ...]
    receipt_sha256: str


def audit_rolling_windows(archive: SimM5Source, template: SimRollingRecipeTemplate,
                          plan: SimRollingWindowPlan) -> SimRollingWindowAudit:
    verified = _verify_window_plan(archive,template,plan)
    sources = materialize_archive_schedule(archive,verified.windows)
    rows = []
    for source in sources:
        features = seal_sim_m5_source(source)
        known = max(max(b.key.bar_end_utc,b.first_known_utc,b.observation.retrieved_at_utc)
                    for b in features.bars)
        rows.append(SimPlannedWindowEvidence(source.event_id,source.decision,len(features.bars),
                                             known,features.source_sha256))
    evidence = tuple(rows)
    digest = _fingerprint(("MFX:SIM:ROLLING:WINDOW:AUDIT:V1",verified.receipt_sha256,evidence))
    return SimRollingWindowAudit(verified.receipt_sha256,evidence,digest)


from forex_trading.quotes import Quote
from dataclasses import replace
from mfx_research.p637_sim_rolling_recipe_schedule import SimRollingPoint


@dataclass(frozen=True, slots=True)
class SimRollingEventInputs:
    event_id: str
    decision: datetime
    quote: Quote | None
    terms: tuple[tuple[str,tuple[object, ...]], ...] = field(repr=False)


def _bind_rolling_inputs(plan: SimRollingWindowPlan,
                         inputs: tuple[SimRollingEventInputs, ...]) -> tuple[SimRollingPoint, ...]:
    if type(inputs) is not tuple or len(inputs) != len(plan.windows):
        raise ValueError("P651_EXACT_INPUT_COVERAGE")
    points = []
    for window,item in zip(plan.windows,inputs):
        if type(item) is not SimRollingEventInputs:
            raise TypeError("P651_EXACT_EVENT_INPUT")
        if (item.event_id,item.decision) != (window.event_id,window.decision):
            raise ValueError("P651_EVENT_INPUT_IDENTITY")
        points.append(SimRollingPoint(replace(window,quote=item.quote),item.terms))
    return tuple(points)


def bind_rolling_inputs(archive: SimM5Source, template: SimRollingRecipeTemplate,
                         plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...]
                         ) -> tuple[SimRollingPoint, ...]:
    verified = _verify_window_plan(archive,template,plan)
    return _bind_rolling_inputs(verified,inputs)


from mfx_research.p627_sim_m5_archive_replay import SimArchiveRecipeCase
from mfx_research.p637_sim_rolling_recipe_schedule import compile_rolling_schedule


@dataclass(frozen=True, slots=True)
class SimCompiledRollingPlan:
    plan_sha256: str
    audit: SimRollingWindowAudit
    points: tuple[SimRollingPoint, ...] = field(repr=False)
    cases: tuple[SimArchiveRecipeCase, ...] = field(repr=False)
    receipt_sha256: str


def compile_planned_rolling_schedule(archive: SimM5Source, template: SimRollingRecipeTemplate,
                                     plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...]
                                     ) -> SimCompiledRollingPlan:
    audit = audit_rolling_windows(archive,template,plan)
    points = _bind_rolling_inputs(plan,inputs)
    cases = compile_rolling_schedule(archive,template,points)
    digest = _fingerprint(("MFX:SIM:ROLLING:COMPILE:V1",plan.receipt_sha256,audit.receipt_sha256,points,cases))
    return SimCompiledRollingPlan(plan.receipt_sha256,audit,points,cases,digest)


from mfx_research.p637_sim_rolling_recipe_schedule import SimRollingReplayReceipt, replay_rolling_schedule


@dataclass(frozen=True, slots=True)
class SimPlannedRollingReplay:
    compiled: SimCompiledRollingPlan = field(repr=False)
    replay: SimRollingReplayReceipt = field(repr=False)
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def _planned_receipt(compiled: SimCompiledRollingPlan, replay: SimRollingReplayReceipt) -> SimPlannedRollingReplay:
    if replay.points_sha256 != _fingerprint(("MFX:SIM:ROLLING:POINTS:V1",compiled.points)):
        raise ValueError("P653_REPLAY_POINT_BINDING")
    digest = _fingerprint(("MFX:SIM:ROLLING:PLANNED:REPLAY:V1",compiled.receipt_sha256,replay.receipt_sha256))
    return SimPlannedRollingReplay(compiled,replay,digest)


def replay_planned_rolling_schedule(archive: SimM5Source, template: SimRollingRecipeTemplate,
                                     plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...]
                                     ) -> SimPlannedRollingReplay:
    compiled = compile_planned_rolling_schedule(archive,template,plan,inputs)
    return _planned_receipt(compiled,replay_rolling_schedule(archive,template,compiled.points))


def verify_planned_rolling_replay(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                                  plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...]
                                  ) -> SimPlannedRollingReplay:
    expected = replay_planned_rolling_schedule(archive,template,plan,inputs)
    if not _same_typed_receipt(receipt,expected):
        raise ValueError("P654_EXACT_PLANNED_REPLAY_REBUILD")
    return expected


from mfx_research.p637_sim_rolling_recipe_schedule import append_rolling_replay


def append_planned_rolling_replay(previous: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                                  plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                                  extended_archive: SimM5Source, extended_plan: SimRollingWindowPlan,
                                  extended_inputs: tuple[SimRollingEventInputs, ...]) -> SimPlannedRollingReplay:
    verified = verify_planned_rolling_replay(previous,archive,template,plan,inputs)
    count = len(plan.windows)
    compiled = compile_planned_rolling_schedule(extended_archive,template,extended_plan,extended_inputs)
    if (len(extended_plan.windows) <= count or extended_plan.first_index != plan.first_index
            or extended_plan.stride != plan.stride
            or not _same_typed_receipt(extended_plan.windows[:count],plan.windows)):
        raise ValueError("P655_PLAN_PREFIX_CHANGED")
    if (not _same_typed_receipt(compiled.points[:count],verified.compiled.points)
            or not _same_typed_receipt(compiled.cases[:count],verified.compiled.cases)
            or not _same_typed_receipt(compiled.audit.windows[:count],verified.compiled.audit.windows)):
        raise ValueError("P655_INPUT_OR_RAW_AUDIT_PREFIX_CHANGED")
    replay = append_rolling_replay(verified.replay,archive,template,verified.compiled.points,
                                    extended_archive,compiled.points[count:])
    return _planned_receipt(compiled,replay)

from mfx_research.p527_sim_catalog_suite import _ENTRY, _NONENTRY
from mfx_research.p030_approved_nonentry_design import read_22_zone_design_manifest


def replay_full_catalog_plan(archive: SimM5Source, template: SimRollingRecipeTemplate,
                             plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...]
                             ) -> SimPlannedRollingReplay:
    """Require all eleven actual detector families at every planned offline decision."""
    pairs = tuple(sorted(set(_ENTRY)|set(_NONENTRY)))
    if type(template) is not SimRollingRecipeTemplate or template.profile.required_pairs != pairs:
        raise ValueError("P656_FULL_CATALOG_PROFILE_REQUIRED")
    result = replay_planned_rolling_schedule(archive,template,plan,inputs)
    labels = {z.label for z in read_22_zone_design_manifest().zones}
    for event in result.replay.archive_replay.events:
        projection = event.computed.computed.derived.evidence.candidate.projection
        if (projection.evaluated_pairs != pairs or projection.unevaluated_pairs
                or len(projection.labels) != len(labels) or {row.label for row in projection.labels} != labels):
            raise ValueError("P656_FULL_CATALOG_COVERAGE_REQUIRED")
    return result
