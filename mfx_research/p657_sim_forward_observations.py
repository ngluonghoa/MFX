"""Offline synthetic MID observations after sealed detector decisions, never trades or fills."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from forex_trading.market_data import MarketBar
from mfx_research.p557_sim_event_windows import _grid
from mfx_research.p607_sim_m5_source import SimM5Source, SimM5Features, _reference_window
from mfx_research.p627_sim_m5_archive_replay import _seal_archive
from mfx_research.p527_sim_catalog_suite import _fingerprint
from decimal import Decimal
from mfx_research.p637_sim_rolling_recipe_schedule import SimRollingRecipeTemplate
from mfx_research.p647_sim_rolling_schedule_plan import (
    SimPlannedRollingReplay, SimRollingWindowPlan, SimRollingEventInputs, verify_planned_rolling_replay,
)
from mfx_research.p577_derived_event_history import _label_states
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt

_M5 = timedelta(minutes=5)


@dataclass(frozen=True, slots=True)
class SimForwardHorizon:
    m5_count: int

    def __post_init__(self) -> None:
        if type(self.m5_count) is not int or not 1 <= self.m5_count <= 288:
            raise ValueError("P657_BOUNDED_M5_HORIZON")


@dataclass(frozen=True, slots=True)
class SimForwardPath:
    decision: datetime
    horizon_end: datetime
    evaluation_asof: datetime
    status: str
    baseline: MarketBar = field(repr=False)
    future: tuple[MarketBar, ...] = field(repr=False)
    receipt_sha256: str


def _forward_path(features: SimM5Features, decision: datetime, horizon: SimForwardHorizon,
                  evaluation_asof: datetime) -> SimForwardPath:
    _grid(decision,_M5)
    if type(horizon) is not SimForwardHorizon:
        raise TypeError("P657_EXACT_HORIZON")
    if (type(evaluation_asof) is not datetime or evaluation_asof.utcoffset() != timedelta(0)
            or not decision <= evaluation_asof <= features.decision):
        raise ValueError("P657_CAUSAL_EVALUATION_CLOCK")
    baseline = _reference_window(features,decision-_M5,decision,decision)[0]
    end = decision+horizon.m5_count*_M5
    rows: tuple[MarketBar, ...] = ()
    if evaluation_asof < end:
        status = "PENDING_HORIZON"
    elif end > features.bars[-1].key.bar_end_utc:
        status = "INCOMPLETE_REFERENCE"
    else:
        try:
            rows = _reference_window(features,decision,end,evaluation_asof)
        except ValueError as exc:
            if str(exc) != "P608_REFERENCE_NOT_KNOWN_AT_ASOF":
                raise
            status = "NOT_KNOWN_AT_EVALUATION"
        else:
            status = "COMPLETE"
    digest = _fingerprint(("MFX:SIM:FORWARD:PATH:V1",decision,end,evaluation_asof,status,baseline,rows))
    return SimForwardPath(decision,end,evaluation_asof,status,baseline,rows,digest)


def read_sim_forward_path(archive: SimM5Source, decision: datetime, horizon: SimForwardHorizon,
                          evaluation_asof: datetime) -> SimForwardPath:
    return _forward_path(_seal_archive(archive),decision,horizon,evaluation_asof)




@dataclass(frozen=True, slots=True)
class SimMidForwardObservation:
    path: SimForwardPath = field(repr=False)
    reference_close: Decimal | None
    final_close: Decimal | None
    high: Decimal | None
    low: Decimal | None
    displacement: Decimal | None
    receipt_sha256: str
    is_trade_return: bool = False
    fill_verified: bool = False


def _mid_observation(path: SimForwardPath) -> SimMidForwardObservation:
    if path.status == "COMPLETE":
        reference = path.baseline.close
        final = path.future[-1].close
        high = max(b.high for b in path.future)
        low = min(b.low for b in path.future)
        values = (reference,final,high,low,final-reference)
    else:
        values = (None,None,None,None,None)
    digest = _fingerprint(("MFX:SIM:FORWARD:MID:V1",path.receipt_sha256,values))
    return SimMidForwardObservation(path,*values,digest)


def observe_sim_forward_mid(archive: SimM5Source, decision: datetime, horizon: SimForwardHorizon,
                            evaluation_asof: datetime) -> SimMidForwardObservation:
    return _mid_observation(read_sim_forward_path(archive,decision,horizon,evaluation_asof))




@dataclass(frozen=True, slots=True)
class SimEventForwardObservation:
    event_id: str
    decision: datetime
    detector_sha256: str
    detector_prefix_sha256: str
    mid: SimMidForwardObservation = field(repr=False)
    receipt_sha256: str


def _bind_event_forward(features: SimM5Features, verified: SimPlannedRollingReplay, index: int,
                        horizon: SimForwardHorizon, evaluation_asof: datetime) -> SimEventForwardObservation:
    if type(index) is not int or not 0 <= index < len(verified.compiled.points):
        raise ValueError("P659_EXACT_EVENT_INDEX")
    point = verified.compiled.points[index]
    event = verified.replay.archive_replay.events[index]
    prefix = verified.replay.archive_replay.prefix_sha256[index]
    clock = event.computed.computed.derived.evidence.candidate.suite.features
    if (clock.event_id,clock.decision) != (point.window.event_id,point.window.decision):
        raise ValueError("P659_EVENT_IDENTITY_DRIFT")
    mid = _mid_observation(_forward_path(features,clock.decision,horizon,evaluation_asof))
    digest = _fingerprint(("MFX:SIM:FORWARD:EVENT:V1",clock.event_id,clock.decision,
                           event.receipt_sha256,prefix,mid.receipt_sha256))
    return SimEventForwardObservation(clock.event_id,clock.decision,event.receipt_sha256,prefix,mid,digest)


def observe_verified_planned_event(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                                  plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                                  index: int, horizon: SimForwardHorizon,
                                  evaluation_asof: datetime) -> SimEventForwardObservation:
    verified = verify_planned_rolling_replay(receipt,archive,template,plan,inputs)
    return _bind_event_forward(_seal_archive(archive),verified,index,horizon,evaluation_asof)


@dataclass(frozen=True, slots=True)
class SimForwardSchedule:
    planned: SimPlannedRollingReplay = field(repr=False)
    horizon: SimForwardHorizon
    evaluation_asof: datetime
    events: tuple[SimEventForwardObservation, ...] = field(repr=False)
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def evaluate_planned_forward_schedule(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                                       plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                                       horizon: SimForwardHorizon, evaluation_asof: datetime) -> SimForwardSchedule:
    verified = verify_planned_rolling_replay(receipt,archive,template,plan,inputs)
    features = _seal_archive(archive)
    events = tuple(_bind_event_forward(features,verified,i,horizon,evaluation_asof)
                   for i in range(len(verified.compiled.points)))
    digest = _fingerprint(("MFX:SIM:FORWARD:SCHEDULE:V1",verified.receipt_sha256,horizon,evaluation_asof,
                           tuple(e.receipt_sha256 for e in events)))
    return SimForwardSchedule(verified,horizon,evaluation_asof,events,digest)




@dataclass(frozen=True, slots=True)
class SimLabelForwardObservation:
    event_id: str
    decision: datetime
    horizon_end: datetime
    label: str
    role: str
    state: str
    path_status: str
    signed_mid_displacement: Decimal | None
    event_receipt_sha256: str


def _signed_mid(role: str, state: str, mid: SimMidForwardObservation) -> Decimal | None:
    if state != "OBSERVED" or mid.displacement is None:
        return None
    if role == "ENTRY_LONG_CANDIDATE":
        return mid.displacement
    if role == "ENTRY_SHORT_CANDIDATE":
        return -mid.displacement
    return None


def _forward_label_rows(schedule: SimForwardSchedule) -> tuple[SimLabelForwardObservation, ...]:
    rows = []
    for observation,event in zip(schedule.events,schedule.planned.replay.archive_replay.events):
        states = _label_states(event.computed.computed.derived.evidence)
        for state in states:
            rows.append(SimLabelForwardObservation(observation.event_id,observation.decision,
                        observation.mid.path.horizon_end,state.label,state.role,state.state,
                        observation.mid.path.status,_signed_mid(state.role,state.state,observation.mid),
                        observation.receipt_sha256))
    return tuple(rows)


def observe_planned_label_horizons(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                                    plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                                    horizon: SimForwardHorizon, evaluation_asof: datetime
                                    ) -> tuple[SimLabelForwardObservation, ...]:
    return _forward_label_rows(evaluate_planned_forward_schedule(receipt,archive,template,plan,inputs,horizon,evaluation_asof))


@dataclass(frozen=True, slots=True)
class SimLabelForwardTotal:
    label: str
    role: str
    observed: int
    not_observed: int
    unevaluated: int
    scored_entry: int
    unresolved_entry: int
    positive_mid: int
    negative_mid: int
    flat_mid: int


def _summarize_label_rows(rows: tuple[SimLabelForwardObservation, ...]) -> tuple[SimLabelForwardTotal, ...]:
    totals = []
    for label in sorted({r.label for r in rows}):
        selected = tuple(r for r in rows if r.label==label)
        role = selected[0].role
        if any(r.role!=role for r in selected):
            raise ValueError("P662_LABEL_ROLE_DRIFT")
        values = tuple(r.signed_mid_displacement for r in selected if r.signed_mid_displacement is not None)
        unresolved = sum(r.state=="OBSERVED" and r.signed_mid_displacement is None for r in selected) if role in (
            "ENTRY_LONG_CANDIDATE","ENTRY_SHORT_CANDIDATE") else 0
        totals.append(SimLabelForwardTotal(label,role,sum(r.state=="OBSERVED" for r in selected),
                      sum(r.state=="NOT_OBSERVED" for r in selected),sum(r.state=="UNEVALUATED" for r in selected),
                      len(values),unresolved,sum(v>0 for v in values),sum(v<0 for v in values),sum(v==0 for v in values)))
    return tuple(totals)


def summarize_planned_label_horizons(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                                      plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                                      horizon: SimForwardHorizon, evaluation_asof: datetime
                                      ) -> tuple[SimLabelForwardTotal, ...]:
    return _summarize_label_rows(observe_planned_label_horizons(receipt,archive,template,plan,inputs,horizon,evaluation_asof))


@dataclass(frozen=True, slots=True)
class SimDisjointForwardCohort:
    label: str
    role: str
    selected_event_ids: tuple[str, ...]
    overlap_excluded_ids: tuple[str, ...]
    scored_count: int
    unresolved_count: int


def _disjoint_forward_cohorts(rows: tuple[SimLabelForwardObservation, ...]) -> tuple[SimDisjointForwardCohort, ...]:
    result = []
    for label in sorted({r.label for r in rows if r.role in ("ENTRY_LONG_CANDIDATE","ENTRY_SHORT_CANDIDATE")}):
        label_rows = tuple(r for r in rows if r.label==label)
        observed = sorted((r for r in label_rows if r.state=="OBSERVED"),key=lambda r:(r.decision,r.event_id))
        selected,excluded = [],[]
        for row in observed:
            if selected and row.decision < selected[-1].horizon_end:
                excluded.append(row.event_id)
            else:
                selected.append(row)
        scored = sum(r.signed_mid_displacement is not None for r in selected)
        result.append(SimDisjointForwardCohort(label,label_rows[0].role,tuple(r.event_id for r in selected),
                                              tuple(excluded),scored,len(selected)-scored))
    return tuple(result)


def select_planned_disjoint_horizons(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                                     plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                                     horizon: SimForwardHorizon, evaluation_asof: datetime
                                     ) -> tuple[SimDisjointForwardCohort, ...]:
    return _disjoint_forward_cohorts(observe_planned_label_horizons(receipt,archive,template,plan,inputs,horizon,evaluation_asof))


@dataclass(frozen=True, slots=True)
class SimForwardFoldRow:
    event_id: str
    decision: datetime
    horizon_end: datetime
    partition: str


def _partition_forward_event(event: SimEventForwardObservation, split_at: datetime) -> SimForwardFoldRow:
    path = event.mid.path
    if event.decision >= split_at:
        partition = "VALIDATION" if path.status=="COMPLETE" else "VALIDATION_UNRESOLVED"
    elif path.horizon_end > split_at:
        partition = "PURGED_CROSS_BOUNDARY"
    elif path.status != "COMPLETE":
        partition = "TRAIN_UNRESOLVED"
    elif any(max(b.first_known_utc,b.observation.retrieved_at_utc)>split_at for b in path.future):
        partition = "PURGED_LATE_KNOWLEDGE"
    else:
        partition = "TRAIN"
    return SimForwardFoldRow(event.event_id,event.decision,path.horizon_end,partition)


def _split_forward_schedule(schedule: SimForwardSchedule, split_at: datetime) -> tuple[SimForwardFoldRow, ...]:
    if (type(split_at) is not datetime or split_at.utcoffset()!=timedelta(0)
            or not schedule.events[0].decision < split_at <= schedule.events[-1].decision):
        raise ValueError("P664_FIXED_CHRONOLOGICAL_SPLIT")
    return tuple(_partition_forward_event(e,split_at) for e in schedule.events)


def split_planned_forward_horizons(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                                    plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                                    horizon: SimForwardHorizon, evaluation_asof: datetime,
                                    split_at: datetime) -> tuple[SimForwardFoldRow, ...]:
    schedule = evaluate_planned_forward_schedule(receipt,archive,template,plan,inputs,horizon,evaluation_asof)
    return _split_forward_schedule(schedule,split_at)


@dataclass(frozen=True, slots=True)
class SimForwardStudy:
    schedule: SimForwardSchedule = field(repr=False)
    labels: tuple[SimLabelForwardObservation, ...] = field(repr=False)
    totals: tuple[SimLabelForwardTotal, ...]
    cohorts: tuple[SimDisjointForwardCohort, ...]
    split_at: datetime
    fold: tuple[SimForwardFoldRow, ...]
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def compute_forward_study(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                          plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                          horizon: SimForwardHorizon, evaluation_asof: datetime,
                          split_at: datetime) -> SimForwardStudy:
    schedule = evaluate_planned_forward_schedule(receipt,archive,template,plan,inputs,horizon,evaluation_asof)
    labels = _forward_label_rows(schedule)
    totals = _summarize_label_rows(labels)
    cohorts = _disjoint_forward_cohorts(labels)
    fold = _split_forward_schedule(schedule,split_at)
    digest = _fingerprint(("MFX:SIM:FORWARD:STUDY:V1",schedule.receipt_sha256,
                           labels,totals,cohorts,split_at,fold))
    return SimForwardStudy(schedule,labels,totals,cohorts,split_at,fold,digest)


def verify_forward_study(study: object, receipt: object, archive: SimM5Source,
                         template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                         inputs: tuple[SimRollingEventInputs, ...], horizon: SimForwardHorizon,
                         evaluation_asof: datetime, split_at: datetime) -> SimForwardStudy:
    expected = compute_forward_study(receipt,archive,template,plan,inputs,horizon,evaluation_asof,split_at)
    if not _same_typed_receipt(study,expected):
        raise ValueError("P665_EXACT_FORWARD_STUDY_REBUILD")
    return expected


@dataclass(frozen=True, slots=True)
class SimForwardPartitionCoverage:
    partition: str
    event_count: int
    labels: tuple[SimLabelForwardTotal, ...]


def summarize_forward_partitions(study: object, receipt: object, archive: SimM5Source,
                                 template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                                 inputs: tuple[SimRollingEventInputs, ...], horizon: SimForwardHorizon,
                                 evaluation_asof: datetime, split_at: datetime
                                 ) -> tuple[SimForwardPartitionCoverage, ...]:
    """Separate eligible SIM partitions and censored/purged rows; no return aggregation."""
    verified = verify_forward_study(study,receipt,archive,template,plan,inputs,horizon,evaluation_asof,split_at)
    result = []
    for partition in ("TRAIN","VALIDATION","TRAIN_UNRESOLVED","VALIDATION_UNRESOLVED",
                      "PURGED_CROSS_BOUNDARY","PURGED_LATE_KNOWLEDGE"):
        ids = {row.event_id for row in verified.fold if row.partition==partition}
        labels = tuple(row for row in verified.labels if row.event_id in ids)
        if partition not in ("TRAIN","VALIDATION"):
            labels = tuple(SimLabelForwardObservation(row.event_id,row.decision,row.horizon_end,
                           row.label,row.role,row.state,row.path_status,None,row.event_receipt_sha256)
                           for row in labels)
        result.append(SimForwardPartitionCoverage(partition,len(ids),_summarize_label_rows(labels)))
    if sum(row.event_count for row in result) != len(verified.schedule.events):
        raise ValueError("P666_EXACT_PARTITION_COVERAGE")
    return tuple(result)
