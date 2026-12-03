"""P687: predeclared multi-fold synthetic study design, without fitting or real OOS authority."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p667_sim_multi_horizon_study import (
    SimFixedHorizonProfile, SimMultiHorizonObservation, SimHorizonLabelSeries, evaluate_fixed_horizons,
    _nested_horizon_evidence, _horizon_label_series,
)
from mfx_research.p607_sim_m5_source import SimM5Source
from mfx_research.p637_sim_rolling_recipe_schedule import SimRollingRecipeTemplate
from mfx_research.p647_sim_rolling_schedule_plan import SimRollingWindowPlan, SimRollingEventInputs


def _m5_clock(value: datetime) -> None:
    if (type(value) is not datetime or value.utcoffset() != timedelta(0)
            or value.minute % 5 or value.second or value.microsecond):
        raise ValueError("P687_EXACT_UTC_M5_CLOCK")


@dataclass(frozen=True, slots=True)
class SimWalkForwardWindow:
    train_start: datetime
    train_end: datetime
    validation_start: datetime
    validation_end: datetime

    def __post_init__(self) -> None:
        for clock in (self.train_start, self.train_end,
                      self.validation_start, self.validation_end):
            _m5_clock(clock)
        if not self.train_start < self.train_end <= self.validation_start < self.validation_end:
            raise ValueError("P687_ORDERED_HALF_OPEN_WINDOWS")


@dataclass(frozen=True, slots=True)
class SimWalkForwardPlan:
    profile: SimFixedHorizonProfile
    windows: tuple[SimWalkForwardWindow, ...]
    embargo_m5: int

    def __post_init__(self) -> None:
        if type(self.profile) is not SimFixedHorizonProfile:
            raise TypeError("P687_EXACT_FIXED_PROFILE")
        if type(self.embargo_m5) is not int or not 0 <= self.embargo_m5 <= 2016:
            raise ValueError("P687_BOUNDED_EMBARGO")
        if type(self.windows) is not tuple or not 2 <= len(self.windows) <= 16:
            raise ValueError("P687_BOUNDED_FOLD_COUNT")
        if any(type(w) is not SimWalkForwardWindow for w in self.windows):
            raise TypeError("P687_EXACT_FOLD_WINDOW")
        horizon = timedelta(minutes=5 * self.profile.horizons[-1].m5_count)
        embargo = timedelta(minutes=5 * self.embargo_m5)
        for i, window in enumerate(self.windows):
            if (window.validation_start - window.train_end < embargo
                    or window.train_end - window.train_start <= horizon
                    or window.validation_end - window.validation_start <= horizon):
                raise ValueError("P687_FOLD_CAPACITY_OR_EMBARGO")
            if i:
                previous = self.windows[i-1]
                if (window.train_start < previous.train_start
                        or window.train_end <= previous.train_end
                        or window.validation_start < previous.validation_end):
                    raise ValueError("P687_FORWARD_NONOVERLAPPING_VALIDATION")

    @property
    def plan_sha256(self) -> str:
        return _fingerprint(("MFX:SIM:WALK:FORWARD:PLAN:V1",
                             self.profile.profile_sha256, self.windows, self.embargo_m5))


def _clock_partition(window: SimWalkForwardWindow, decision: datetime,
                     horizon_end: datetime) -> str:
    _m5_clock(decision)
    _m5_clock(horizon_end)
    if horizon_end <= decision:
        raise ValueError("P688_POSITIVE_HORIZON_REQUIRED")
    if window.train_start <= decision < window.train_end:
        return "TRAIN" if horizon_end <= window.train_end else "PURGED_TRAIN_BOUNDARY"
    if window.validation_start <= decision < window.validation_end:
        return ("VALIDATION" if horizon_end <= window.validation_end
                else "PURGED_VALIDATION_BOUNDARY")
    if window.train_end <= decision < window.validation_start:
        return "EMBARGO_OR_GAP"
    return "OUTSIDE"


def _causal_partition(window: SimWalkForwardWindow, decision: datetime,
                      horizon_end: datetime, status: str,
                      available_at: datetime | None) -> str:
    partition = _clock_partition(window, decision, horizon_end)
    if partition not in ("TRAIN", "VALIDATION"):
        return partition
    if status not in ("COMPLETE", "PENDING_HORIZON", "INCOMPLETE_REFERENCE",
                      "NOT_KNOWN_AT_EVALUATION"):
        raise ValueError("P689_UNKNOWN_PATH_STATUS")
    if status != "COMPLETE":
        if available_at is not None:
            raise ValueError("P689_UNRESOLVED_AVAILABILITY")
        return partition + "_UNRESOLVED"
    if (type(available_at) is not datetime or available_at.utcoffset() != timedelta(0)
            or available_at < horizon_end):
        raise ValueError("P689_EXACT_OUTCOME_AVAILABILITY")
    cutoff = window.train_end if partition == "TRAIN" else window.validation_end
    return partition if available_at <= cutoff else "PURGED_" + partition + "_LATE_KNOWLEDGE"


@dataclass(frozen=True, slots=True)
class SimWalkForwardEvent:
    fold_index: int
    event_id: str
    decision: datetime
    partitions: tuple[str, ...]
    joint_partition: str
    evidence_sha256: str


def _project_events(design: SimWalkForwardPlan, observation: SimMultiHorizonObservation
                    ) -> tuple[SimWalkForwardEvent, ...]:
    if observation.profile != design.profile:
        raise ValueError("P690_PROFILE_MISMATCH")
    nested = _nested_horizon_evidence(observation)
    rows = []
    for index, window in enumerate(design.windows):
        for anchor, series in zip(nested, zip(*(s.events for s in observation.schedules),
                                             strict=True), strict=True):
            first = series[0]
            partitions = []
            for event in series:
                path = event.mid.path
                known = max(max(b.first_known_utc, b.observation.retrieved_at_utc)
                            for b in path.future) if path.status == "COMPLETE" else None
                partitions.append(_causal_partition(window, event.decision, path.horizon_end,
                                                     path.status, known))
            memberships = tuple(partitions)
            clock_joint = memberships[-1]
            if clock_joint in ("TRAIN", "VALIDATION") and any(p != clock_joint for p in memberships):
                raise ValueError("P690_INCONSISTENT_NESTED_ELIGIBILITY")
            identity = (index, first.event_id, first.decision, memberships, clock_joint)
            digest = _fingerprint(("MFX:SIM:WALK:EVENT:V1", design.plan_sha256,
                                   observation.receipt_sha256, anchor.receipt_sha256, identity))
            rows.append(SimWalkForwardEvent(*identity, digest))
    return tuple(rows)


def project_walk_forward(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                         rolling_plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                         evaluation_asof: datetime, design: SimWalkForwardPlan
                         ) -> tuple[SimWalkForwardEvent, ...]:
    if type(design) is not SimWalkForwardPlan:
        raise TypeError("P690_EXACT_WALK_FORWARD_PLAN")
    observation = evaluate_fixed_horizons(receipt, archive, template, rolling_plan,
                                          inputs, design.profile, evaluation_asof)
    return _project_events(design, observation)


@dataclass(frozen=True, slots=True)
class SimWalkForwardLabel:
    fold_index: int
    event_id: str
    decision: datetime
    label: str
    role: str
    state: str
    joint_partition: str
    signed_mid: tuple[Decimal | None, ...]
    evidence_sha256: str


def _project_labels(observation: SimMultiHorizonObservation,
                    events: tuple[SimWalkForwardEvent, ...]) -> tuple[SimWalkForwardLabel, ...]:
    labels_by_event: dict[str, list[SimHorizonLabelSeries]] = {}
    for row in _horizon_label_series(observation):
        labels_by_event.setdefault(row.event_id, []).append(row)
    result = []
    for event in events:
        labels = labels_by_event[event.event_id]
        if len({r.label for r in labels}) != len(labels):
            raise ValueError("P691_DUPLICATE_LABEL_IDENTITY")
        for label in labels:
            if label.decision != event.decision:
                raise ValueError("P691_LABEL_CLOCK_DRIFT")
            signed = (label.signed_mid if event.joint_partition in ("TRAIN", "VALIDATION")
                      else (None,)*len(label.horizons))
            identity = (event.fold_index, event.event_id, event.decision, label.label,
                        label.role, label.state, event.joint_partition, signed)
            digest = _fingerprint(("MFX:SIM:WALK:LABEL:V1", event.evidence_sha256,
                                   label.evidence_sha256, identity))
            result.append(SimWalkForwardLabel(*identity, digest))
    return tuple(result)


def project_walk_forward_labels(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                                rolling_plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                                evaluation_asof: datetime, design: SimWalkForwardPlan
                                ) -> tuple[SimWalkForwardLabel, ...]:
    if type(design) is not SimWalkForwardPlan:
        raise TypeError("P691_EXACT_WALK_FORWARD_PLAN")
    observation = evaluate_fixed_horizons(receipt, archive, template, rolling_plan,
                                          inputs, design.profile, evaluation_asof)
    return _project_labels(observation, _project_events(design, observation))


@dataclass(frozen=True, slots=True)
class SimWalkForwardCohort:
    fold_index: int
    label: str
    role: str
    partition: str
    selected_ids: tuple[str, ...]
    overlap_excluded_ids: tuple[str, ...]
    jointly_complete_ids: tuple[str, ...]
    unresolved_ids: tuple[str, ...]


def _select_fold_cohorts(design: SimWalkForwardPlan, labels: tuple[SimWalkForwardLabel, ...]
                         ) -> tuple[SimWalkForwardCohort, ...]:
    horizon = timedelta(minutes=5*design.profile.horizons[-1].m5_count)
    groups: dict[tuple[int, str, str], list[SimWalkForwardLabel]] = {}
    for row in labels:
        if row.role in ("ENTRY_LONG_CANDIDATE", "ENTRY_SHORT_CANDIDATE"):
            groups.setdefault((row.fold_index, row.label, row.role), []).append(row)
    result = []
    for (index, label, role), rows in sorted(groups.items()):
        for partition in ("TRAIN", "VALIDATION"):
            states = (partition, partition+"_UNRESOLVED", "PURGED_"+partition+"_LATE_KNOWLEDGE")
            eligible = sorted((r for r in rows if r.state == "OBSERVED"
                               and r.joint_partition in states), key=lambda r: (r.decision, r.event_id))
            selected: list[SimWalkForwardLabel] = []
            excluded: list[str] = []
            for row in eligible:
                if selected and row.decision < selected[-1].decision+horizon:
                    excluded.append(row.event_id)
                else:
                    selected.append(row)
            ids = tuple(r.event_id for r in selected)
            complete = tuple(r.event_id for r in selected if r.joint_partition == partition
                             and all(v is not None for v in r.signed_mid))
            result.append(SimWalkForwardCohort(index, label, role, partition, ids,
                          tuple(excluded), complete, tuple(i for i in ids if i not in complete)))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SimWalkForwardDirectionalTotal:
    fold_index: int
    label: str
    partition: str
    m5_count: int
    selected: int
    matched: int
    unresolved: int
    positive: int
    negative: int
    flat: int


def _directional_totals(design: SimWalkForwardPlan, labels: tuple[SimWalkForwardLabel, ...],
                        cohorts: tuple[SimWalkForwardCohort, ...]
                        ) -> tuple[SimWalkForwardDirectionalTotal, ...]:
    keyed = {(r.fold_index, r.label, r.event_id): r for r in labels}
    if len(keyed) != len(labels):
        raise ValueError("P693_DUPLICATE_LABEL_EVENT")
    result = []
    for cohort in cohorts:
        rows = tuple(keyed[(cohort.fold_index, cohort.label, i)]
                     for i in cohort.jointly_complete_ids)
        for index, horizon in enumerate(design.profile.horizons):
            values = tuple(r.signed_mid[index] for r in rows)
            if any(v is None for v in values):
                raise ValueError("P693_INCOMPLETE_MATCHED_COHORT")
            known = tuple(v for v in values if v is not None)
            result.append(SimWalkForwardDirectionalTotal(
                cohort.fold_index, cohort.label, cohort.partition, horizon.m5_count,
                len(cohort.selected_ids), len(known), len(cohort.unresolved_ids),
                sum(v > 0 for v in known), sum(v < 0 for v in known), sum(v == 0 for v in known)))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SimWalkForwardCoverage:
    fold_index: int
    partition_counts: tuple[tuple[str, int], ...]
    eligible_training: int
    eligible_validation: int
    nonempty_train_and_validation: bool


def _fold_coverage(design: SimWalkForwardPlan, events: tuple[SimWalkForwardEvent, ...]
                   ) -> tuple[SimWalkForwardCoverage, ...]:
    states = ("TRAIN", "VALIDATION", "TRAIN_UNRESOLVED", "VALIDATION_UNRESOLVED",
              "PURGED_TRAIN_BOUNDARY", "PURGED_VALIDATION_BOUNDARY",
              "PURGED_TRAIN_LATE_KNOWLEDGE", "PURGED_VALIDATION_LATE_KNOWLEDGE",
              "EMBARGO_OR_GAP", "OUTSIDE")
    expected_ids = tuple(r.event_id for r in events if r.fold_index == 0)
    if not expected_ids or len(set(expected_ids)) != len(expected_ids):
        raise ValueError("P694_EXACT_EVENT_UNIVERSE")
    if any(not 0 <= r.fold_index < len(design.windows) or r.joint_partition not in states
           for r in events):
        raise ValueError("P694_UNKNOWN_FOLD_OR_PARTITION")
    result = []
    assigned_validation: set[str] = set()
    for index in range(len(design.windows)):
        rows = tuple(r for r in events if r.fold_index == index)
        if tuple(r.event_id for r in rows) != expected_ids:
            raise ValueError("P694_FOLD_EVENT_UNIVERSE_DRIFT")
        validation = {r.event_id for r in rows if "VALIDATION" in r.joint_partition}
        if assigned_validation.intersection(validation):
            raise ValueError("P694_REUSED_VALIDATION_EVENT")
        assigned_validation.update(validation)
        counts = tuple((s, sum(r.joint_partition == s for r in rows)) for s in states)
        train, test = counts[0][1], counts[1][1]
        result.append(SimWalkForwardCoverage(index, counts, train, test, bool(train and test)))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SimWalkForwardStudy:
    plan_sha256: str
    observation_sha256: str
    events: tuple[SimWalkForwardEvent, ...] = field(repr=False)
    labels: tuple[SimWalkForwardLabel, ...] = field(repr=False)
    cohorts: tuple[SimWalkForwardCohort, ...]
    totals: tuple[SimWalkForwardDirectionalTotal, ...]
    coverage: tuple[SimWalkForwardCoverage, ...]
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def compute_walk_forward_study(receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                               rolling_plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                               evaluation_asof: datetime, design: SimWalkForwardPlan
                               ) -> SimWalkForwardStudy:
    if type(design) is not SimWalkForwardPlan:
        raise TypeError("P695_EXACT_WALK_FORWARD_PLAN")
    observation = evaluate_fixed_horizons(receipt, archive, template, rolling_plan,
                                          inputs, design.profile, evaluation_asof)
    events = _project_events(design, observation)
    labels = _project_labels(observation, events)
    cohorts = _select_fold_cohorts(design, labels)
    totals = _directional_totals(design, labels, cohorts)
    coverage = _fold_coverage(design, events)
    identity = (design.plan_sha256, observation.receipt_sha256, events, labels, cohorts, totals, coverage)
    digest = _fingerprint(("MFX:SIM:WALK:STUDY:V1", identity))
    return SimWalkForwardStudy(*identity, digest)


def verify_walk_forward_study(study: object, receipt: object, archive: SimM5Source,
                              template: SimRollingRecipeTemplate, rolling_plan: SimRollingWindowPlan,
                              inputs: tuple[SimRollingEventInputs, ...], evaluation_asof: datetime,
                              design: SimWalkForwardPlan) -> SimWalkForwardStudy:
    expected = compute_walk_forward_study(receipt, archive, template, rolling_plan,
                                          inputs, evaluation_asof, design)
    if not _same_typed_receipt(study, expected):
        raise ValueError("P695_EXACT_STUDY_REBUILD")
    return expected


def extend_walk_forward_study(study: object, receipt: object, archive: SimM5Source,
                               template: SimRollingRecipeTemplate, rolling_plan: SimRollingWindowPlan,
                               inputs: tuple[SimRollingEventInputs, ...], evaluation_asof: datetime,
                               design: SimWalkForwardPlan, appended: SimWalkForwardWindow
                               ) -> SimWalkForwardStudy:
    """Append one predeclared fold on the same sealed observation, never revise prior folds."""
    prior = verify_walk_forward_study(study, receipt, archive, template, rolling_plan,
                                     inputs, evaluation_asof, design)
    extended = SimWalkForwardPlan(design.profile, (*design.windows, appended), design.embargo_m5)
    current = compute_walk_forward_study(receipt, archive, template, rolling_plan,
                                         inputs, evaluation_asof, extended)
    n = len(design.windows)
    # Event and label receipts intentionally bind the new plan digest. Compare their
    # semantic projections, not the digest that necessarily changes with the plan.
    def events(rows):
        return tuple((r.fold_index, r.event_id, r.decision, r.partitions, r.joint_partition)
                     for r in rows if r.fold_index < n)
    def labels(rows):
        return tuple((r.fold_index, r.event_id, r.decision, r.label, r.role, r.state,
                      r.joint_partition, r.signed_mid) for r in rows if r.fold_index < n)
    if (events(prior.events) != events(current.events)
            or labels(prior.labels) != labels(current.labels)
            or prior.observation_sha256 != current.observation_sha256
            or prior.coverage != current.coverage[:n]
            or prior.cohorts != tuple(r for r in current.cohorts if r.fold_index < n)
            or prior.totals != tuple(r for r in current.totals if r.fold_index < n)):
        raise ValueError("P696_HISTORICAL_FOLD_CHANGED")
    return current
