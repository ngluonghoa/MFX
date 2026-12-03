"""Fixed-design cross-fold SIM validation evidence; no fit, signal or market OOS."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from math import gcd

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p607_sim_m5_source import SimM5Source
from mfx_research.p637_sim_rolling_recipe_schedule import SimRollingRecipeTemplate
from mfx_research.p647_sim_rolling_schedule_plan import SimRollingWindowPlan, SimRollingEventInputs
from mfx_research.p687_sim_walk_forward import (
    SimWalkForwardPlan, SimWalkForwardWindow, SimWalkForwardStudy, SimWalkForwardEvent,
    SimWalkForwardLabel, SimWalkForwardCohort, verify_walk_forward_study,
    extend_walk_forward_study,
)

_VALIDATION = frozenset(("VALIDATION", "VALIDATION_UNRESOLVED",
                         "PURGED_VALIDATION_BOUNDARY", "PURGED_VALIDATION_LATE_KNOWLEDGE"))
_COHORT_STATES = _VALIDATION - {"PURGED_VALIDATION_BOUNDARY"}
_ENTRY_ROLES = frozenset(("ENTRY_LONG_CANDIDATE", "ENTRY_SHORT_CANDIDATE"))


@dataclass(frozen=True, slots=True)
class SimValidationEvent:
    fold_index: int
    event_id: str
    decision: datetime
    partition: str


def _validation_events(design: SimWalkForwardPlan, events: tuple[SimWalkForwardEvent, ...]
                       ) -> tuple[SimValidationEvent, ...]:
    """One canonical validation census including boundary-purged and unresolved events."""
    rows = []
    seen: set[str] = set()
    for event in events:
        if not 0 <= event.fold_index < len(design.windows):
            raise ValueError("P697_UNKNOWN_FOLD")
        window = design.windows[event.fold_index]
        in_window = window.validation_start <= event.decision < window.validation_end
        is_validation = event.joint_partition in _VALIDATION
        if in_window != is_validation:
            raise ValueError("P697_VALIDATION_CLOCK_MISMATCH")
        if is_validation:
            if event.event_id in seen:
                raise ValueError("P697_DUPLICATE_VALIDATION_EVENT")
            seen.add(event.event_id)
            rows.append(SimValidationEvent(event.fold_index, event.event_id,
                                           event.decision, event.joint_partition))
    return tuple(sorted(rows, key=lambda r: (r.fold_index, r.decision, r.event_id)))


@dataclass(frozen=True, slots=True)
class SimValidationLabel:
    fold_index: int
    event_id: str
    decision: datetime
    label: str
    role: str
    state: str
    partition: str
    signed_mid: tuple[Decimal | None, ...]


def _validation_labels(events: tuple[SimValidationEvent, ...],
                       labels: tuple[SimWalkForwardLabel, ...], horizon_count: int
                       ) -> tuple[SimValidationLabel, ...]:
    event_map = {(e.fold_index, e.event_id): e for e in events}
    rows = []
    seen: set[tuple[int, str, str]] = set()
    roles: dict[str, str] = {}
    covered: set[tuple[int, str]] = set()
    for label in labels:
        key = (label.fold_index, label.event_id)
        if key not in event_map:
            continue
        event = event_map[key]
        identity = (*key, label.label)
        if (identity in seen or label.decision != event.decision
                or label.joint_partition != event.partition
                or len(label.signed_mid) != horizon_count
                or roles.setdefault(label.label, label.role) != label.role):
            raise ValueError("P698_LABEL_IDENTITY_OR_CLOCK_DRIFT")
        if ((event.partition != "VALIDATION" or label.role not in _ENTRY_ROLES
             or label.state != "OBSERVED") and any(v is not None for v in label.signed_mid)):
            raise ValueError("P698_INELIGIBLE_OUTCOME")
        if any(v is not None and (type(v) is not Decimal or not v.is_finite())
               for v in label.signed_mid):
            raise ValueError("P698_EXACT_FINITE_MID")
        seen.add(identity)
        covered.add(key)
        rows.append(SimValidationLabel(*key, label.decision, label.label, label.role,
                                       label.state, event.partition, label.signed_mid))
    if covered != set(event_map):
        raise ValueError("P698_MISSING_EVENT_LABEL_EVIDENCE")
    return tuple(sorted(rows, key=lambda r: (r.fold_index, r.decision, r.event_id, r.label)))


@dataclass(frozen=True, slots=True)
class SimValidationCohort:
    fold_index: int
    label: str
    role: str
    selected: tuple[str, ...]
    overlap_excluded: tuple[str, ...]
    complete: tuple[str, ...]
    unresolved: tuple[str, ...]


def _validation_cohorts(design: SimWalkForwardPlan, labels: tuple[SimValidationLabel, ...],
                        cohorts: tuple[SimWalkForwardCohort, ...]
                        ) -> tuple[SimValidationCohort, ...]:
    horizon = timedelta(minutes=5 * design.profile.horizons[-1].m5_count)
    groups: dict[tuple[int, str, str], list[SimValidationLabel]] = {}
    for row in labels:
        if row.role in _ENTRY_ROLES:
            groups.setdefault((row.fold_index, row.label, row.role), []).append(row)
    result = []
    seen: set[tuple[int, str, str]] = set()
    for cohort in cohorts:
        if cohort.partition != "VALIDATION":
            continue
        key = (cohort.fold_index, cohort.label, cohort.role)
        if key in seen or cohort.role not in _ENTRY_ROLES:
            raise ValueError("P699_DUPLICATE_OR_NONENTRY_COHORT")
        seen.add(key)
        eligible = sorted((r for r in groups.get(key, [])
                           if r.state == "OBSERVED" and r.partition in _COHORT_STATES),
                          key=lambda r: (r.decision, r.event_id))
        chosen: list[SimValidationLabel] = []
        excluded = []
        for row in eligible:
            if chosen and row.decision < chosen[-1].decision + horizon:
                excluded.append(row.event_id)
            else:
                chosen.append(row)
        selected = tuple(r.event_id for r in chosen)
        complete = tuple(r.event_id for r in chosen if r.partition == "VALIDATION"
                         and all(v is not None for v in r.signed_mid))
        unresolved = tuple(i for i in selected if i not in complete)
        if (selected, tuple(excluded), complete, unresolved) != (
                cohort.selected_ids, cohort.overlap_excluded_ids,
                cohort.jointly_complete_ids, cohort.unresolved_ids):
            raise ValueError("P699_EXACT_COHORT_MEMBERSHIP")
        result.append(SimValidationCohort(*key, selected, tuple(excluded), complete, unresolved))
    if not set(groups).issubset(seen):
        raise ValueError("P699_MISSING_VALIDATION_COHORT")
    return tuple(sorted(result, key=lambda r: (r.fold_index, r.label, r.role)))


@dataclass(frozen=True, slots=True)
class SimValidationFoldCount:
    fold_index: int
    label: str
    role: str
    horizon: int
    selected: int
    matched: int
    unresolved: int
    positive: int
    negative: int
    flat: int


def _fold_counts(design: SimWalkForwardPlan, labels: tuple[SimValidationLabel, ...],
                 cohorts: tuple[SimValidationCohort, ...], totals: tuple
                 ) -> tuple[SimValidationFoldCount, ...]:
    by_key = {(r.fold_index, r.label, r.event_id): r for r in labels}
    if len(by_key) != len(labels):
        raise ValueError("P700_DUPLICATE_LABEL_EVENT")
    expected = {}
    for cohort in cohorts:
        for i, horizon in enumerate(design.profile.horizons):
            values = tuple(by_key[(cohort.fold_index, cohort.label, identity)].signed_mid[i]
                           for identity in cohort.complete)
            if any(v is None for v in values):
                raise ValueError("P700_INCOMPLETE_MATCHED")
            known = tuple(v for v in values if v is not None)
            row = SimValidationFoldCount(
                cohort.fold_index, cohort.label, cohort.role, horizon.m5_count,
                len(cohort.selected), len(known), len(cohort.unresolved),
                sum(v > 0 for v in known), sum(v < 0 for v in known), sum(v == 0 for v in known))
            key = (row.fold_index, row.label, row.horizon)
            if key in expected:
                raise ValueError("P700_DUPLICATE_FOLD_TOTAL")
            expected[key] = row
    actual = {}
    for row in totals:
        if row.partition == "VALIDATION":
            key = (row.fold_index, row.label, row.m5_count)
            if key in actual:
                raise ValueError("P700_DUPLICATE_REPORTED_TOTAL")
            actual[key] = (row.selected, row.matched, row.unresolved,
                           row.positive, row.negative, row.flat)
    if actual != {key: (r.selected, r.matched, r.unresolved, r.positive, r.negative, r.flat)
                  for key, r in expected.items()}:
        raise ValueError("P700_FOLD_TOTAL_MISMATCH")
    return tuple(expected[key] for key in sorted(expected))


@dataclass(frozen=True, slots=True)
class SimValidationPooledCount:
    label: str
    role: str
    horizon: int
    selected: int
    matched: int
    unresolved: int
    positive: int
    negative: int
    flat: int
    supported_folds: int


def _pool_counts(rows: tuple[SimValidationFoldCount, ...]) -> tuple[SimValidationPooledCount, ...]:
    grouped: dict[tuple[str, str, int], list[SimValidationFoldCount]] = {}
    seen = set()
    for row in rows:
        key = (row.fold_index, row.label, row.horizon)
        if (key in seen or row.selected != row.matched + row.unresolved
                or row.matched != row.positive + row.negative + row.flat
                or min(row.selected, row.matched, row.unresolved, row.positive,
                       row.negative, row.flat) < 0):
            raise ValueError("P700_COUNT_CONSERVATION")
        seen.add(key)
        grouped.setdefault((row.label, row.role, row.horizon), []).append(row)
    return tuple(SimValidationPooledCount(*key, sum(r.selected for r in items),
                 sum(r.matched for r in items), sum(r.unresolved for r in items),
                 sum(r.positive for r in items), sum(r.negative for r in items),
                 sum(r.flat for r in items), sum(r.matched > 0 for r in items))
                 for key, items in sorted(grouped.items()))


@dataclass(frozen=True, slots=True)
class SimValidationFraction:
    numerator: int
    denominator: int


def _fraction(numerator: int, denominator: int) -> SimValidationFraction | None:
    if denominator == 0:
        return None
    if not 0 <= numerator <= denominator:
        raise ValueError("P701_FRACTION_RANGE")
    divisor = gcd(numerator, denominator)
    return SimValidationFraction(numerator // divisor, denominator // divisor)


@dataclass(frozen=True, slots=True)
class SimValidationFractionSummary:
    label: str
    role: str
    horizon: int
    pooled_positive: SimValidationFraction | None
    equal_fold_positive: SimValidationFraction | None
    supported_fold_ids: tuple[int, ...]
    unsupported_fold_ids: tuple[int, ...]


def _fraction_summaries(design: SimWalkForwardPlan, rows: tuple[SimValidationFoldCount, ...],
                        pooled: tuple[SimValidationPooledCount, ...]
                        ) -> tuple[SimValidationFractionSummary, ...]:
    result = []
    for item in pooled:
        eligible = tuple(sorted((r for r in rows if (r.label, r.role, r.horizon)
                                 == (item.label, item.role, item.horizon) and r.matched),
                                key=lambda r: r.fold_index))
        numerator, denominator = 0, 1
        for row in eligible:
            numerator = numerator * row.matched + row.positive * denominator
            denominator *= row.matched
            divisor = gcd(numerator, denominator)
            numerator, denominator = numerator // divisor, denominator // divisor
        fold_ids = tuple(r.fold_index for r in eligible)
        if len(set(fold_ids)) != len(fold_ids) or item.supported_folds != len(fold_ids):
            raise ValueError("P701_FOLD_SUPPORT_MISMATCH")
        result.append(SimValidationFractionSummary(
            item.label, item.role, item.horizon, _fraction(item.positive, item.matched),
            _fraction(numerator, denominator * len(eligible)) if eligible else None,
            fold_ids, tuple(i for i in range(len(design.windows)) if i not in fold_ids)))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SimValidationUnresolvedBounds:
    label: str
    role: str
    horizon: int
    selected: int
    unresolved: int
    minimum_positive: SimValidationFraction | None
    maximum_positive: SimValidationFraction | None
    interpretation: str = "DETERMINISTIC_UNRESOLVED_BOUNDS_NOT_CONFIDENCE_INTERVAL"


def _unresolved_bounds(pooled: tuple[SimValidationPooledCount, ...]
                       ) -> tuple[SimValidationUnresolvedBounds, ...]:
    return tuple(SimValidationUnresolvedBounds(
        r.label, r.role, r.horizon, r.selected, r.unresolved,
        _fraction(r.positive, r.selected), _fraction(r.positive + r.unresolved, r.selected))
        for r in pooled)


@dataclass(frozen=True, slots=True)
class SimValidationFoldDirection:
    label: str
    role: str
    horizon: int
    favorable: tuple[int, ...]
    unfavorable: tuple[int, ...]
    tied: tuple[int, ...]
    unsupported: tuple[int, ...]


def _fold_direction(design: SimWalkForwardPlan, rows: tuple[SimValidationFoldCount, ...],
                    pooled: tuple[SimValidationPooledCount, ...]
                    ) -> tuple[SimValidationFoldDirection, ...]:
    result = []
    for item in pooled:
        eligible = {r.fold_index: r for r in rows if (r.label, r.role, r.horizon)
                    == (item.label, item.role, item.horizon) and r.matched}
        if any(not 0 <= i < len(design.windows) for i in eligible):
            raise ValueError("P703_FOLD_INDEX")
        favorable, unfavorable, tied, unsupported = [], [], [], []
        for i in range(len(design.windows)):
            if i not in eligible:
                unsupported.append(i)
            elif eligible[i].positive > eligible[i].negative:
                favorable.append(i)
            elif eligible[i].positive < eligible[i].negative:
                unfavorable.append(i)
            else:
                tied.append(i)
        result.append(SimValidationFoldDirection(item.label, item.role, item.horizon,
                       tuple(favorable), tuple(unfavorable), tuple(tied), tuple(unsupported)))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SimValidationLabelCoverage:
    label: str
    role: str
    total_events: int
    present: int
    absent: int
    observed: int
    partition_counts: tuple[tuple[str, int], ...]


def _label_coverage(events: tuple[SimValidationEvent, ...],
                    labels: tuple[SimValidationLabel, ...],
                    universe: tuple[SimWalkForwardLabel, ...]
                    ) -> tuple[SimValidationLabelCoverage, ...]:
    roles: dict[str, str] = {}
    for row in universe:
        if roles.setdefault(row.label, row.role) != row.role:
            raise ValueError("P704_ROLE_DRIFT")
    result = []
    for label, role in sorted(roles.items()):
        present = tuple(r for r in labels if r.label == label)
        if len(present) > len(events) or any(r.role != role for r in present):
            raise ValueError("P704_LABEL_CENSUS")
        result.append(SimValidationLabelCoverage(
            label, role, len(events), len(present), len(events) - len(present),
            sum(r.state == "OBSERVED" for r in present),
            tuple((p, sum(r.partition == p for r in present)) for p in sorted(_VALIDATION))))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SimValidationReport:
    plan_sha256: str
    study_sha256: str
    events: tuple[SimValidationEvent, ...]
    labels: tuple[SimValidationLabel, ...]
    cohorts: tuple[SimValidationCohort, ...]
    fold_counts: tuple[SimValidationFoldCount, ...]
    pooled: tuple[SimValidationPooledCount, ...]
    fractions: tuple[SimValidationFractionSummary, ...]
    unresolved_bounds: tuple[SimValidationUnresolvedBounds, ...]
    directions: tuple[SimValidationFoldDirection, ...]
    coverage: tuple[SimValidationLabelCoverage, ...]
    receipt_sha256: str
    action: str = "NO_SIGNAL"
    market_oos_verified: bool = False
    release_ready: bool = False


def _report_verified(study: SimWalkForwardStudy, design: SimWalkForwardPlan
                     ) -> SimValidationReport:
    events = _validation_events(design, study.events)
    labels = _validation_labels(events, study.labels, len(design.profile.horizons))
    cohorts = _validation_cohorts(design, labels, study.cohorts)
    counts = _fold_counts(design, labels, cohorts, study.totals)
    pooled = _pool_counts(counts)
    payload = (study.plan_sha256, study.receipt_sha256, events, labels, cohorts, counts, pooled,
               _fraction_summaries(design, counts, pooled), _unresolved_bounds(pooled),
               _fold_direction(design, counts, pooled), _label_coverage(events, labels, study.labels))
    return SimValidationReport(*payload, _fingerprint(payload))


def compute_validation_report(study: SimWalkForwardStudy, receipt: object,
                              archive: SimM5Source, template: SimRollingRecipeTemplate,
                              plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                              evaluation_asof: datetime, design: SimWalkForwardPlan
                              ) -> SimValidationReport:
    verified = verify_walk_forward_study(study, receipt, archive, template, plan, inputs,
                                         evaluation_asof, design)
    return _report_verified(verified, design)


def verify_validation_report(report: SimValidationReport, study: SimWalkForwardStudy,
                             receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                             plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                             evaluation_asof: datetime, design: SimWalkForwardPlan
                             ) -> SimValidationReport:
    expected = compute_validation_report(study, receipt, archive, template, plan, inputs,
                                         evaluation_asof, design)
    if not _same_typed_receipt(report, expected):
        raise ValueError("P705_EXACT_REPORT_MISMATCH")
    return expected


def extend_validation_report(report: SimValidationReport, study: SimWalkForwardStudy,
                             receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                             plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                             evaluation_asof: datetime, design: SimWalkForwardPlan,
                             appended: SimWalkForwardWindow) -> SimValidationReport:
    prior = verify_validation_report(report, study, receipt, archive, template, plan, inputs,
                                     evaluation_asof, design)
    extended = extend_walk_forward_study(study, receipt, archive, template, plan, inputs,
                                          evaluation_asof, design, appended)
    from dataclasses import replace
    result = _report_verified(extended, replace(design, windows=(*design.windows, appended)))
    boundary = len(design.windows)
    for old, new in ((prior.events, result.events), (prior.labels, result.labels),
                     (prior.cohorts, result.cohorts), (prior.fold_counts, result.fold_counts)):
        if old != tuple(r for r in new if r.fold_index < boundary):
            raise ValueError("P706_HISTORICAL_VALIDATION_CHANGED")
    return result
