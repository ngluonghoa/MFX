"""Fixed multi-horizon synthetic observation design, not parameter selection or live trading."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p657_sim_forward_observations import SimForwardHorizon, SimForwardSchedule, _bind_event_forward, _forward_label_rows, _split_forward_schedule
from mfx_research.p607_sim_m5_source import SimM5Source
from mfx_research.p627_sim_m5_archive_replay import _seal_archive, _require_archive_extension
from mfx_research.p637_sim_rolling_recipe_schedule import SimRollingRecipeTemplate
from mfx_research.p647_sim_rolling_schedule_plan import (
    SimRollingWindowPlan, SimRollingEventInputs, verify_planned_rolling_replay,
    append_planned_rolling_replay, SimPlannedRollingReplay,
)


@dataclass(frozen=True, slots=True)
class SimFixedHorizonProfile:
    horizons: tuple[SimForwardHorizon, ...]

    def __post_init__(self) -> None:
        if type(self.horizons) is not tuple or not 2 <= len(self.horizons) <= 8:
            raise ValueError("P667_BOUNDED_FIXED_HORIZONS")
        if any(type(h) is not SimForwardHorizon for h in self.horizons):
            raise TypeError("P667_EXACT_HORIZON")
        counts = tuple(h.m5_count for h in self.horizons)
        if counts != tuple(sorted(set(counts))):
            raise ValueError("P667_CANONICAL_DISTINCT_HORIZONS")

    @property
    def profile_sha256(self) -> str:
        return _fingerprint(("MFX:SIM:FIXED:HORIZONS:V1",self.horizons))


@dataclass(frozen=True, slots=True)
class SimMultiHorizonObservation:
    profile: SimFixedHorizonProfile
    detector_sha256: str
    evaluation_asof: datetime
    schedules: tuple[SimForwardSchedule, ...] = field(repr=False)
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def evaluate_fixed_horizons(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                            plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                            profile: SimFixedHorizonProfile, evaluation_asof: datetime
                            ) -> SimMultiHorizonObservation:
    if type(profile) is not SimFixedHorizonProfile:
        raise TypeError("P668_EXACT_FIXED_PROFILE")
    verified = verify_planned_rolling_replay(receipt,archive,template,plan,inputs)
    features = _seal_archive(archive)
    schedules = []
    for horizon in profile.horizons:
        events = tuple(_bind_event_forward(features,verified,i,horizon,evaluation_asof)
                       for i in range(len(verified.compiled.points)))
        digest = _fingerprint(("MFX:SIM:FORWARD:SCHEDULE:V1",verified.receipt_sha256,horizon,evaluation_asof,
                               tuple(e.receipt_sha256 for e in events)))
        schedules.append(SimForwardSchedule(verified,horizon,evaluation_asof,events,digest))
    result = tuple(schedules)
    digest = _fingerprint(("MFX:SIM:MULTI:HORIZON:V1",profile.profile_sha256,verified.receipt_sha256,
                           evaluation_asof,tuple(s.receipt_sha256 for s in result)))
    return SimMultiHorizonObservation(profile,verified.receipt_sha256,evaluation_asof,result,digest)



@dataclass(frozen=True, slots=True)
class SimNestedHorizonEvidence:
    event_id: str
    completed_horizons: tuple[int, ...]
    unresolved_horizons: tuple[int, ...]
    receipt_sha256: str


def _nested_horizon_evidence(observation: SimMultiHorizonObservation) -> tuple[SimNestedHorizonEvidence, ...]:
    rows = []
    for series in zip(*(s.events for s in observation.schedules),strict=True):
        anchor = series[0]
        complete, unresolved = [], []
        previous = ()
        for h,event in zip(observation.profile.horizons,series,strict=True):
            path = event.mid.path
            if (event.event_id,event.decision,event.detector_sha256,event.detector_prefix_sha256,path.baseline) != (
                    anchor.event_id,anchor.decision,anchor.detector_sha256,anchor.detector_prefix_sha256,anchor.mid.path.baseline):
                raise ValueError("P669_NESTED_EVENT_IDENTITY")
            if path.status == "COMPLETE":
                if unresolved or len(path.future)!=h.m5_count or path.future[:len(previous)]!=previous:
                    raise ValueError("P669_NESTED_PREFIX_DRIFT")
                complete.append(h.m5_count)
                previous = path.future
            else:
                unresolved.append(h.m5_count)
        digest = _fingerprint(("MFX:SIM:NESTED:HORIZON:V1",anchor.event_id,
                               tuple(e.receipt_sha256 for e in series),tuple(complete),tuple(unresolved)))
        rows.append(SimNestedHorizonEvidence(anchor.event_id,tuple(complete),tuple(unresolved),digest))
    return tuple(rows)


def audit_nested_horizons(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                          plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                          profile: SimFixedHorizonProfile, evaluation_asof: datetime
                          ) -> tuple[SimNestedHorizonEvidence, ...]:
    return _nested_horizon_evidence(evaluate_fixed_horizons(receipt,archive,template,plan,inputs,profile,evaluation_asof))



@dataclass(frozen=True, slots=True)
class SimHorizonLabelSeries:
    event_id: str
    decision: datetime
    label: str
    role: str
    state: str
    horizons: tuple[int, ...]
    statuses: tuple[str, ...]
    signed_mid: tuple[Decimal | None, ...]
    evidence_sha256: str


def _horizon_label_series(observation: SimMultiHorizonObservation) -> tuple[SimHorizonLabelSeries, ...]:
    _nested_horizon_evidence(observation)
    rows = []
    for series in zip(*(_forward_label_rows(s) for s in observation.schedules),strict=True):
        first = series[0]
        identity = (first.event_id,first.decision,first.label,first.role,first.state)
        if any((r.event_id,r.decision,r.label,r.role,r.state)!=identity for r in series):
            raise ValueError("P670_LABEL_IDENTITY_DRIFT")
        horizons = tuple(h.m5_count for h in observation.profile.horizons)
        statuses = tuple(r.path_status for r in series)
        values = tuple(r.signed_mid_displacement for r in series)
        digest = _fingerprint(("MFX:SIM:HORIZON:LABEL:V1",identity,horizons,statuses,values,
                               tuple(r.event_receipt_sha256 for r in series)))
        rows.append(SimHorizonLabelSeries(*identity,horizons,statuses,values,digest))
    return tuple(rows)


def observe_horizon_labels(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                           plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                           profile: SimFixedHorizonProfile, evaluation_asof: datetime
                           ) -> tuple[SimHorizonLabelSeries, ...]:
    return _horizon_label_series(evaluate_fixed_horizons(receipt,archive,template,plan,inputs,profile,evaluation_asof))



@dataclass(frozen=True, slots=True)
class SimMatchedHorizonCoverage:
    label: str
    role: str
    observed_entry_ids: tuple[str, ...]
    matched_ids: tuple[str, ...]
    unresolved_ids: tuple[str, ...]
    unevaluated_count: int


def _matched_horizon_coverage(rows: tuple[SimHorizonLabelSeries, ...]) -> tuple[SimMatchedHorizonCoverage, ...]:
    result = []
    for label in sorted({r.label for r in rows}):
        subset = tuple(r for r in rows if r.label == label)
        if any(r.role != subset[0].role for r in subset):
            raise ValueError("P671_LABEL_ROLE_DRIFT")
        eligible = tuple(r for r in subset if r.state == "OBSERVED" and r.role in (
                         "ENTRY_LONG_CANDIDATE","ENTRY_SHORT_CANDIDATE"))
        matched = tuple(r.event_id for r in eligible if all(v is not None for v in r.signed_mid))
        unresolved = tuple(r.event_id for r in eligible if r.event_id not in matched)
        result.append(SimMatchedHorizonCoverage(label,subset[0].role,tuple(r.event_id for r in eligible),
                                               matched,unresolved,sum(r.state == "UNEVALUATED" for r in subset)))
    return tuple(result)


def matched_horizon_coverage(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                             plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                             profile: SimFixedHorizonProfile, evaluation_asof: datetime
                             ) -> tuple[SimMatchedHorizonCoverage, ...]:
    return _matched_horizon_coverage(observe_horizon_labels(receipt,archive,template,plan,inputs,profile,evaluation_asof))



@dataclass(frozen=True, slots=True)
class SimJointHorizonCohort:
    label: str
    role: str
    longest_m5_count: int
    selected_ids: tuple[str, ...]
    overlap_excluded_ids: tuple[str, ...]
    jointly_complete_ids: tuple[str, ...]
    unresolved_ids: tuple[str, ...]


def _joint_horizon_cohorts(rows: tuple[SimHorizonLabelSeries, ...]) -> tuple[SimJointHorizonCohort, ...]:
    result = []
    for coverage in _matched_horizon_coverage(rows):
        if coverage.role not in ("ENTRY_LONG_CANDIDATE","ENTRY_SHORT_CANDIDATE"):
            continue
        subset = tuple(r for r in rows if r.label == coverage.label)
        longest = subset[0].horizons[-1]
        if any(r.horizons != subset[0].horizons for r in subset):
            raise ValueError("P672_FIXED_HORIZON_DRIFT")
        ordered = sorted((r for r in subset if r.event_id in coverage.observed_entry_ids),
                         key=lambda r:(r.decision,r.event_id))
        selected,excluded = [],[]
        for row in ordered:
            if selected and row.decision < selected[-1].decision+timedelta(minutes=5*longest):
                excluded.append(row.event_id)
            else:
                selected.append(row)
        ids = tuple(r.event_id for r in selected)
        result.append(SimJointHorizonCohort(coverage.label,coverage.role,longest,ids,tuple(excluded),
                      tuple(i for i in ids if i in coverage.matched_ids),
                      tuple(i for i in ids if i not in coverage.matched_ids)))
    return tuple(result)


def select_joint_horizon_cohorts(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                                 plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                                 profile: SimFixedHorizonProfile, evaluation_asof: datetime
                                 ) -> tuple[SimJointHorizonCohort, ...]:
    return _joint_horizon_cohorts(observe_horizon_labels(receipt,archive,template,plan,inputs,profile,evaluation_asof))



@dataclass(frozen=True, slots=True)
class SimJointHorizonFold:
    event_id: str
    partition: str
    longest_m5_count: int
    individual_partitions: tuple[str, ...]


def _joint_horizon_fold(observation: SimMultiHorizonObservation, split_at: datetime
                        ) -> tuple[SimJointHorizonFold, ...]:
    _nested_horizon_evidence(observation)
    folds = tuple(_split_forward_schedule(s,split_at) for s in observation.schedules)
    result = []
    for series in zip(*folds,strict=True):
        last = series[-1]
        if any((r.event_id,r.decision)!=(last.event_id,last.decision) for r in series):
            raise ValueError("P673_FOLD_IDENTITY_DRIFT")
        result.append(SimJointHorizonFold(last.event_id,last.partition,
                      observation.profile.horizons[-1].m5_count,tuple(r.partition for r in series)))
    return tuple(result)


def partition_fixed_horizons(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                             plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                             profile: SimFixedHorizonProfile, evaluation_asof: datetime,
                             split_at: datetime) -> tuple[SimJointHorizonFold, ...]:
    return _joint_horizon_fold(evaluate_fixed_horizons(receipt,archive,template,plan,inputs,profile,evaluation_asof),split_at)



@dataclass(frozen=True, slots=True)
class SimHorizonAgreement:
    label: str
    partition: str
    first_m5_count: int
    second_m5_count: int
    matched_count: int
    same_sign: int
    different_sign: int


def _mid_sign(value: Decimal) -> int:
    return (value>0)-(value<0)


def _paired_horizon_agreement(rows: tuple[SimHorizonLabelSeries, ...],
                              cohorts: tuple[SimJointHorizonCohort, ...],
                              folds: tuple[SimJointHorizonFold, ...]
                              ) -> tuple[SimHorizonAgreement, ...]:
    result = []
    for cohort in cohorts:
        subset = tuple(r for r in rows if r.label==cohort.label)
        horizons = subset[0].horizons
        for partition in ("TRAIN","VALIDATION"):
            ids = {f.event_id for f in folds if f.partition==partition}
            matched = tuple(r for r in subset if r.event_id in ids and r.event_id in cohort.jointly_complete_ids)
            for i,(first,second) in enumerate(zip(horizons,horizons[1:])):
                pairs = tuple((r.signed_mid[i],r.signed_mid[i+1]) for r in matched)
                if any(a is None or b is None for a,b in pairs):
                    raise ValueError("P674_UNRESOLVED_MATCHED_PAIR")
                same = sum(_mid_sign(a)==_mid_sign(b) for a,b in pairs if a is not None and b is not None)
                result.append(SimHorizonAgreement(cohort.label,partition,first,second,len(pairs),same,len(pairs)-same))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SimMultiHorizonStudy:
    observation: SimMultiHorizonObservation = field(repr=False)
    split_at: datetime
    labels: tuple[SimHorizonLabelSeries, ...] = field(repr=False)
    coverage: tuple[SimMatchedHorizonCoverage, ...]
    cohorts: tuple[SimJointHorizonCohort, ...]
    folds: tuple[SimJointHorizonFold, ...]
    agreement: tuple[SimHorizonAgreement, ...]
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def compute_multi_horizon_study(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                                 plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                                 profile: SimFixedHorizonProfile, evaluation_asof: datetime,
                                 split_at: datetime) -> SimMultiHorizonStudy:
    observation = evaluate_fixed_horizons(receipt,archive,template,plan,inputs,profile,evaluation_asof)
    return _study_from_observation(observation,split_at)


def _study_from_observation(observation: SimMultiHorizonObservation,
                            split_at: datetime) -> SimMultiHorizonStudy:
    labels = _horizon_label_series(observation)
    coverage = _matched_horizon_coverage(labels)
    cohorts = _joint_horizon_cohorts(labels)
    folds = _joint_horizon_fold(observation,split_at)
    agreement = _paired_horizon_agreement(labels,cohorts,folds)
    digest = _fingerprint(("MFX:SIM:MULTI:HORIZON:STUDY:V1",observation.receipt_sha256,split_at,
                           labels,coverage,cohorts,folds,agreement))
    return SimMultiHorizonStudy(observation,split_at,labels,coverage,cohorts,folds,agreement,digest)


def verify_multi_horizon_study(study: object, receipt: object, archive: SimM5Source,
                                template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                                inputs: tuple[SimRollingEventInputs, ...], profile: SimFixedHorizonProfile,
                                evaluation_asof: datetime, split_at: datetime) -> SimMultiHorizonStudy:
    expected = compute_multi_horizon_study(receipt,archive,template,plan,inputs,profile,evaluation_asof,split_at)
    if not _same_typed_receipt(study,expected):
        raise ValueError("P675_EXACT_MULTI_HORIZON_STUDY_REBUILD")
    return expected


@dataclass(frozen=True, slots=True)
class SimJointPartitionCoverage:
    partition: str
    event_count: int
    selected_label_events: int
    jointly_complete_label_events: int
    unresolved_label_events: int


def summarize_multi_horizon_partitions(study: object, receipt: object, archive: SimM5Source,
                                       template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                                       inputs: tuple[SimRollingEventInputs, ...], profile: SimFixedHorizonProfile,
                                       evaluation_asof: datetime, split_at: datetime
                                       ) -> tuple[SimJointPartitionCoverage, ...]:
    """Report matched sample availability, never select a preferred horizon."""
    verified = verify_multi_horizon_study(study,receipt,archive,template,plan,inputs,profile,evaluation_asof,split_at)
    result = []
    for partition in ("TRAIN","VALIDATION","TRAIN_UNRESOLVED","VALIDATION_UNRESOLVED",
                      "PURGED_CROSS_BOUNDARY","PURGED_LATE_KNOWLEDGE"):
        ids = {f.event_id for f in verified.folds if f.partition==partition}
        selected = sum(len(ids.intersection(c.selected_ids)) for c in verified.cohorts)
        complete = sum(len(ids.intersection(c.jointly_complete_ids)) for c in verified.cohorts)
        if partition not in ("TRAIN","VALIDATION"):
            complete = 0
        result.append(SimJointPartitionCoverage(partition,len(ids),selected,complete,selected-complete))
    if sum(r.event_count for r in result)!=len(verified.folds):
        raise ValueError("P676_EXACT_PARTITION_COVERAGE")
    return tuple(result)

def _require_forward_maturation(previous: SimMultiHorizonObservation,
                                current: SimMultiHorizonObservation) -> None:
    if (not _same_typed_receipt(previous.profile, current.profile)
            or current.evaluation_asof <= previous.evaluation_asof):
        raise ValueError("P677_FIXED_PROFILE_FORWARD_CLOCK")
    for old_schedule, new_schedule in zip(previous.schedules, current.schedules, strict=True):
        for old, new in zip(old_schedule.events, new_schedule.events[:len(old_schedule.events)], strict=True):
            old_path, new_path = old.mid.path, new.mid.path
            if not _same_typed_receipt(
                (old.event_id, old.decision, old.detector_sha256, old.detector_prefix_sha256,
                 old_path.horizon_end, old_path.baseline),
                (new.event_id, new.decision, new.detector_sha256, new.detector_prefix_sha256,
                 new_path.horizon_end, new_path.baseline),
            ):
                raise ValueError("P677_CAUSAL_EVENT_PREFIX_CHANGED")
            if old_path.status == "COMPLETE" and (
                new_path.status != "COMPLETE"
                or not _same_typed_receipt(
                    (old_path.future, old.mid.reference_close, old.mid.final_close,
                     old.mid.high, old.mid.low, old.mid.displacement),
                    (new_path.future, new.mid.reference_close, new.mid.final_close,
                     new.mid.high, new.mid.low, new.mid.displacement),
                )
            ):
                raise ValueError("P677_COMPLETED_OBSERVATION_CHANGED")


def advance_fixed_horizon_clock(previous: object, receipt: object, archive: SimM5Source,
                                template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                                inputs: tuple[SimRollingEventInputs, ...], profile: SimFixedHorizonProfile,
                                previous_asof: datetime, current_asof: datetime
                                ) -> SimMultiHorizonObservation:
    """Advance observation availability on a fixed verified synthetic archive."""
    old = evaluate_fixed_horizons(receipt, archive, template, plan, inputs, profile, previous_asof)
    if not _same_typed_receipt(previous, old):
        raise ValueError("P677_EXACT_PREVIOUS_OBSERVATION")
    current = evaluate_fixed_horizons(receipt, archive, template, plan, inputs, profile, current_asof)
    _require_forward_maturation(old, current)
    return current

def extend_fixed_horizon_archive(previous: object, receipt: object, archive: SimM5Source,
                                 template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                                 inputs: tuple[SimRollingEventInputs, ...], profile: SimFixedHorizonProfile,
                                 previous_asof: datetime, extended_archive: SimM5Source,
                                 extended_receipt: object, current_asof: datetime
                                 ) -> SimMultiHorizonObservation:
    """Mature outcomes using strictly appended raw references, not revised decisions."""
    old = evaluate_fixed_horizons(receipt, archive, template, plan, inputs, profile, previous_asof)
    if not _same_typed_receipt(previous, old):
        raise ValueError("P678_EXACT_PREVIOUS_OBSERVATION")
    _require_archive_extension(_seal_archive(archive), _seal_archive(extended_archive))
    current = evaluate_fixed_horizons(
        extended_receipt, extended_archive, template, plan, inputs, profile, current_asof)
    _require_forward_maturation(old, current)
    return current


def extend_fixed_horizon_schedule(previous: object, receipt: object, archive: SimM5Source,
                                  template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                                  inputs: tuple[SimRollingEventInputs, ...], profile: SimFixedHorizonProfile,
                                  previous_asof: datetime, extended_archive: SimM5Source,
                                  extended_plan: SimRollingWindowPlan,
                                  extended_inputs: tuple[SimRollingEventInputs, ...], current_asof: datetime
                                  ) -> SimMultiHorizonObservation:
    """Append actual causal detector decisions without replacing prior observations."""
    old = evaluate_fixed_horizons(receipt, archive, template, plan, inputs, profile, previous_asof)
    if not _same_typed_receipt(previous, old):
        raise ValueError("P679_EXACT_PREVIOUS_OBSERVATION")
    if any(w.decision <= previous_asof for w in extended_plan.windows[len(plan.windows):]):
        raise ValueError("P679_RETROACTIVE_DETECTOR_DECISION")
    new_receipt = append_planned_rolling_replay(
        receipt, archive, template, plan, inputs, extended_archive, extended_plan, extended_inputs)
    current = evaluate_fixed_horizons(
        new_receipt, extended_archive, template, extended_plan, extended_inputs, profile, current_asof)
    _require_forward_maturation(old, current)
    return current

@dataclass(frozen=True, slots=True)
class SimHorizonSnapshot:
    archive: SimM5Source = field(repr=False)
    plan: SimRollingWindowPlan = field(repr=False)
    inputs: tuple[SimRollingEventInputs, ...] = field(repr=False)
    replay: SimPlannedRollingReplay = field(repr=False)
    evaluation_asof: datetime


def _verified_snapshot(snapshot: SimHorizonSnapshot, template: SimRollingRecipeTemplate,
                       profile: SimFixedHorizonProfile) -> SimMultiHorizonObservation:
    if type(snapshot) is not SimHorizonSnapshot:
        raise TypeError("P680_EXACT_SNAPSHOT")
    return evaluate_fixed_horizons(snapshot.replay, snapshot.archive, template, snapshot.plan,
                                   snapshot.inputs, profile, snapshot.evaluation_asof)


def _require_snapshot_transition(previous: SimHorizonSnapshot, current: SimHorizonSnapshot,
                                 old: SimMultiHorizonObservation, new: SimMultiHorizonObservation) -> None:
    _require_archive_extension(_seal_archive(previous.archive), _seal_archive(current.archive))
    count = len(previous.plan.windows)
    if (current.plan.first_index != previous.plan.first_index
            or current.plan.stride != previous.plan.stride
            or not _same_typed_receipt(current.plan.windows[:count], previous.plan.windows)
            or not _same_typed_receipt(current.inputs[:count], previous.inputs)
            or not _same_typed_receipt(current.replay.compiled.audit.windows[:count],
                                       previous.replay.compiled.audit.windows)):
        raise ValueError("P680_SNAPSHOT_PREFIX_CHANGED")
    if any(w.decision <= previous.evaluation_asof for w in current.plan.windows[count:]):
        raise ValueError("P680_RETROACTIVE_DECISION")
    _require_forward_maturation(old, new)


def _verified_maturation(previous: SimHorizonSnapshot, current: SimHorizonSnapshot,
                         template: SimRollingRecipeTemplate, profile: SimFixedHorizonProfile
                         ) -> tuple[SimMultiHorizonObservation, SimMultiHorizonObservation]:
    if type(previous) is not SimHorizonSnapshot or type(current) is not SimHorizonSnapshot:
        raise TypeError("P680_EXACT_SNAPSHOT")
    old = _verified_snapshot(previous, template, profile)
    new = _verified_snapshot(current, template, profile)
    _require_snapshot_transition(previous, current, old, new)
    return old, new

@dataclass(frozen=True, slots=True)
class SimHorizonMaturationRow:
    event_id: str
    m5_count: int
    previous_status: str | None
    current_status: str
    previous_receipt: str | None
    current_receipt: str


@dataclass(frozen=True, slots=True)
class SimHorizonMaturationAudit:
    previous_sha256: str
    current_sha256: str
    rows: tuple[SimHorizonMaturationRow, ...]
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def _maturation_audit(old: SimMultiHorizonObservation,
                      new: SimMultiHorizonObservation) -> SimHorizonMaturationAudit:
    rows = []
    for horizon, before, after in zip(new.profile.horizons, old.schedules, new.schedules, strict=True):
        for index, event in enumerate(after.events):
            prior = before.events[index] if index < len(before.events) else None
            rows.append(SimHorizonMaturationRow(
                event.event_id, horizon.m5_count, prior.mid.path.status if prior else None,
                event.mid.path.status, prior.receipt_sha256 if prior else None, event.receipt_sha256))
    result = tuple(rows)
    digest = _fingerprint(("MFX:SIM:HORIZON:MATURATION:V1", old.receipt_sha256, new.receipt_sha256, result))
    return SimHorizonMaturationAudit(old.receipt_sha256, new.receipt_sha256, result, digest)


def audit_fixed_horizon_maturation(previous: SimHorizonSnapshot, current: SimHorizonSnapshot,
                                   template: SimRollingRecipeTemplate, profile: SimFixedHorizonProfile
                                   ) -> SimHorizonMaturationAudit:
    return _maturation_audit(*_verified_maturation(previous, current, template, profile))


@dataclass(frozen=True, slots=True)
class SimLabelMaturationTotal:
    label: str
    role: str
    m5_count: int
    already_complete: int
    newly_complete: int
    still_unresolved: int
    new_observed_entry: int
    new_complete_entry: int
    new_unevaluated: int


def _label_maturation_totals(old: SimMultiHorizonObservation,
                             new: SimMultiHorizonObservation) -> tuple[SimLabelMaturationTotal, ...]:
    before = {(r.event_id, r.label): r for r in _horizon_label_series(old)}
    after = _horizon_label_series(new)
    result = []
    for label in sorted({r.label for r in after}):
        rows = tuple(r for r in after if r.label == label)
        for row in rows:
            prior = before.get((row.event_id, row.label))
            if prior is not None and (prior.decision, prior.role, prior.state) != (
                    row.decision, row.role, row.state):
                raise ValueError("P681_PRIOR_LABEL_STATE_CHANGED")
        for index, horizon in enumerate(new.profile.horizons):
            existing = tuple((before[(r.event_id, r.label)], r) for r in rows
                             if (r.event_id, r.label) in before and r.state == "OBSERVED"
                             and r.role in ("ENTRY_LONG_CANDIDATE", "ENTRY_SHORT_CANDIDATE"))
            fresh = tuple(r for r in rows if (r.event_id, r.label) not in before)
            new_entries = tuple(r for r in fresh if r.state == "OBSERVED" and r.role in (
                                "ENTRY_LONG_CANDIDATE", "ENTRY_SHORT_CANDIDATE"))
            result.append(SimLabelMaturationTotal(
                label, rows[0].role, horizon.m5_count,
                sum(a.signed_mid[index] is not None for a, _ in existing),
                sum(a.signed_mid[index] is None and b.signed_mid[index] is not None for a, b in existing),
                sum(b.signed_mid[index] is None for _, b in existing), len(new_entries),
                sum(r.signed_mid[index] is not None for r in new_entries),
                sum(r.state == "UNEVALUATED" for r in fresh)))
    return tuple(result)


def summarize_label_maturation(previous: SimHorizonSnapshot, current: SimHorizonSnapshot,
                               template: SimRollingRecipeTemplate, profile: SimFixedHorizonProfile
                               ) -> tuple[SimLabelMaturationTotal, ...]:
    """Separate newly available observed entry labels from unevaluated labels."""
    return _label_maturation_totals(*_verified_maturation(previous, current, template, profile))

@dataclass(frozen=True, slots=True)
class SimHorizonPartitionMaturation:
    event_id: str
    previous_partition: str | None
    current_partition: str


def _partition_maturation(old: SimMultiHorizonObservation, new: SimMultiHorizonObservation,
                           split_at: datetime) -> tuple[SimHorizonPartitionMaturation, ...]:
    prior = {r.event_id:r.partition for r in _joint_horizon_fold(old, split_at)}
    allowed = {
        "TRAIN": ("TRAIN",),
        "TRAIN_UNRESOLVED": ("TRAIN_UNRESOLVED", "PURGED_LATE_KNOWLEDGE"),
        "VALIDATION": ("VALIDATION",),
        "VALIDATION_UNRESOLVED": ("VALIDATION_UNRESOLVED", "VALIDATION"),
        "PURGED_CROSS_BOUNDARY": ("PURGED_CROSS_BOUNDARY",),
        "PURGED_LATE_KNOWLEDGE": ("PURGED_LATE_KNOWLEDGE",),
    }
    rows = []
    for row in _joint_horizon_fold(new, split_at):
        before = prior.get(row.event_id)
        if row.partition not in (allowed[before] if before is not None else (
                "VALIDATION", "VALIDATION_UNRESOLVED")):
            raise ValueError("P682_RETROACTIVE_PARTITION_CHANGE")
        rows.append(SimHorizonPartitionMaturation(row.event_id, before, row.partition))
    return tuple(rows)


def audit_fixed_partition_maturation(previous: SimHorizonSnapshot, current: SimHorizonSnapshot,
                                     template: SimRollingRecipeTemplate, profile: SimFixedHorizonProfile,
                                     split_at: datetime) -> tuple[SimHorizonPartitionMaturation, ...]:
    old, new = _verified_maturation(previous, current, template, profile)
    return _partition_maturation(old, new, split_at)


@dataclass(frozen=True, slots=True)
class SimJointCohortMaturation:
    label: str
    retained_selected_ids: tuple[str, ...]
    retained_excluded_ids: tuple[str, ...]
    newly_complete_ids: tuple[str, ...]
    new_selected_ids: tuple[str, ...]
    new_excluded_ids: tuple[str, ...]


def _cohort_maturation(previous: tuple[SimJointHorizonCohort, ...],
                        current: tuple[SimJointHorizonCohort, ...]) -> tuple[SimJointCohortMaturation, ...]:
    prior = {c.label:c for c in previous}
    if tuple(c.label for c in previous) != tuple(c.label for c in current):
        raise ValueError("P683_FIXED_ENTRY_CATALOG")
    result = []
    for cohort in current:
        old = prior[cohort.label]
        n, m = len(old.selected_ids), len(old.overlap_excluded_ids)
        if ((old.role,old.longest_m5_count) != (cohort.role,cohort.longest_m5_count)
                or cohort.selected_ids[:n] != old.selected_ids
                or cohort.overlap_excluded_ids[:m] != old.overlap_excluded_ids
                or not set(old.jointly_complete_ids).issubset(cohort.jointly_complete_ids)):
            raise ValueError("P683_HISTORICAL_COHORT_CHANGED")
        result.append(SimJointCohortMaturation(
            cohort.label, old.selected_ids, old.overlap_excluded_ids,
            tuple(i for i in old.unresolved_ids if i in cohort.jointly_complete_ids),
            cohort.selected_ids[n:],cohort.overlap_excluded_ids[m:]))
    return tuple(result)


def audit_joint_cohort_maturation(previous: SimHorizonSnapshot, current: SimHorizonSnapshot,
                                  template: SimRollingRecipeTemplate, profile: SimFixedHorizonProfile
                                  ) -> tuple[SimJointCohortMaturation, ...]:
    old,new = _verified_maturation(previous,current,template,profile)
    return _cohort_maturation(_joint_horizon_cohorts(_horizon_label_series(old)),
                              _joint_horizon_cohorts(_horizon_label_series(new)))

@dataclass(frozen=True, slots=True)
class SimStudyMaturation:
    profile_sha256: str
    split_at: datetime
    previous_study_sha256: str
    current_study_sha256: str
    observation_audit: SimHorizonMaturationAudit
    label_totals: tuple[SimLabelMaturationTotal, ...]
    partitions: tuple[SimHorizonPartitionMaturation, ...]
    cohorts: tuple[SimJointCohortMaturation, ...]
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def audit_study_maturation(previous: SimHorizonSnapshot, current: SimHorizonSnapshot,
                           template: SimRollingRecipeTemplate, profile: SimFixedHorizonProfile,
                           split_at: datetime) -> SimStudyMaturation:
    old,new = _verified_maturation(previous,current,template,profile)
    return _study_maturation_from_observations(old, new, profile, split_at)


def _study_maturation_from_observations(old: SimMultiHorizonObservation, new: SimMultiHorizonObservation,
                                       profile: SimFixedHorizonProfile, split_at: datetime) -> SimStudyMaturation:
    before,after = _study_from_observation(old,split_at),_study_from_observation(new,split_at)
    audit = _maturation_audit(old,new)
    labels = _label_maturation_totals(old,new)
    partitions = _partition_maturation(old,new,split_at)
    cohorts = _cohort_maturation(before.cohorts,after.cohorts)
    identity = (profile.profile_sha256,split_at,before.receipt_sha256,after.receipt_sha256,
                audit,labels,partitions,cohorts)
    digest = _fingerprint(("MFX:SIM:STUDY:MATURATION:V1",identity))
    return SimStudyMaturation(*identity,digest)


@dataclass(frozen=True, slots=True)
class SimStudyMaturationHistory:
    profile_sha256: str
    split_at: datetime
    transitions: tuple[SimStudyMaturation, ...] = field(repr=False)
    prefix_sha256: tuple[str, ...]
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def _history_from_transitions(transitions: tuple[SimStudyMaturation, ...], profile: SimFixedHorizonProfile,
                              split_at: datetime) -> SimStudyMaturationHistory:
    prefix: list[str] = []
    for index,transition in enumerate(transitions):
        if index and transitions[index-1].current_study_sha256 != transition.previous_study_sha256:
            raise ValueError("P685_STUDY_LINK_CHANGED")
        previous = prefix[-1] if prefix else "GENESIS"
        prefix.append(_fingerprint(("MFX:SIM:STUDY:MATURATION:LINK:V1",previous,transition.receipt_sha256)))
    links = tuple(prefix)
    digest = _fingerprint(("MFX:SIM:STUDY:MATURATION:HISTORY:V1",profile.profile_sha256,split_at,links))
    return SimStudyMaturationHistory(profile.profile_sha256,split_at,transitions,links,digest)


def _replay_maturation_with_tail(snapshots: tuple[SimHorizonSnapshot, ...],
                                template: SimRollingRecipeTemplate, profile: SimFixedHorizonProfile,
                                split_at: datetime) -> tuple[SimStudyMaturationHistory, SimMultiHorizonObservation]:
    if type(snapshots) is not tuple or not 2 <= len(snapshots) <= 16:
        raise ValueError("P685_BOUNDED_SNAPSHOT_HISTORY")
    if type(snapshots[0]) is not SimHorizonSnapshot or type(snapshots[1]) is not SimHorizonSnapshot:
        raise TypeError("P680_EXACT_SNAPSHOT")
    old = _verified_snapshot(snapshots[0], template, profile)
    transitions = []
    for previous, current in zip(snapshots, snapshots[1:]):
        new = _verified_snapshot(current, template, profile)
        _require_snapshot_transition(previous, current, old, new)
        transitions.append(_study_maturation_from_observations(old, new, profile, split_at))
        old = new
    return _history_from_transitions(tuple(transitions), profile, split_at), old


def replay_study_maturation(snapshots: tuple[SimHorizonSnapshot, ...],
                            template: SimRollingRecipeTemplate, profile: SimFixedHorizonProfile,
                            split_at: datetime) -> SimStudyMaturationHistory:
    """Rebuild a bounded sequence; each snapshot is verified once in this call."""
    return _replay_maturation_with_tail(snapshots, template, profile, split_at)[0]


def verify_study_maturation_history(history: object, snapshots: tuple[SimHorizonSnapshot, ...],
                                     template: SimRollingRecipeTemplate, profile: SimFixedHorizonProfile,
                                     split_at: datetime) -> SimStudyMaturationHistory:
    expected = replay_study_maturation(snapshots,template,profile,split_at)
    if not _same_typed_receipt(history,expected):
        raise ValueError("P686_EXACT_MATURATION_HISTORY")
    return expected


def append_study_maturation_history(history: object, snapshots: tuple[SimHorizonSnapshot, ...],
                                     appended: SimHorizonSnapshot, template: SimRollingRecipeTemplate,
                                     profile: SimFixedHorizonProfile, split_at: datetime
                                     ) -> SimStudyMaturationHistory:
    # Independently rebuild the supplied prefix before considering the append.
    # Reuse observations only inside this invocation; no cache or receipt trust.
    prior, old = _replay_maturation_with_tail(snapshots, template, profile, split_at)
    if not _same_typed_receipt(history, prior):
        raise ValueError("P686_EXACT_MATURATION_HISTORY")
    if len(snapshots) == 16:
        raise ValueError("P685_BOUNDED_SNAPSHOT_HISTORY")
    new = _verified_snapshot(appended, template, profile)
    _require_snapshot_transition(snapshots[-1], appended, old, new)
    transition = _study_maturation_from_observations(old, new, profile, split_at)
    current = _history_from_transitions((*prior.transitions, transition), profile, split_at)
    size = len(prior.transitions)
    if (not _same_typed_receipt(current.transitions[:size],prior.transitions)
            or current.prefix_sha256[:size] != prior.prefix_sha256):
        raise ValueError("P686_MATURATION_PREFIX_CHANGED")
    return current
