"""Exact matched-cohort signed MID displacement summaries; not trade returns."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from fractions import Fraction

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p607_sim_m5_source import SimM5Source
from mfx_research.p637_sim_rolling_recipe_schedule import SimRollingRecipeTemplate
from mfx_research.p647_sim_rolling_schedule_plan import SimRollingWindowPlan, SimRollingEventInputs
from mfx_research.p687_sim_walk_forward import SimWalkForwardPlan, SimWalkForwardStudy
from mfx_research.p697_sim_walk_validation_report import (
    SimValidationReport, SimValidationCohort, SimValidationLabel, SimValidationPooledCount,
)
from mfx_research.p707_sim_fixed_holdout import SimHoldoutEvidence, SimHoldoutFreeze, SimHoldoutWindow
from mfx_research.p717_sim_holdout_comparison import (
    SimComparisonKey, SimHoldoutComparison, SimSignedFraction, _signed, verify_holdout_comparison,
)


def _cohort_index(rows: tuple[SimValidationCohort, ...]
                  ) -> dict[tuple[int, str, str], SimValidationCohort]:
    index = {}
    for row in rows:
        key = (row.fold_index, row.label, row.role)
        selected, complete, unresolved = map(set, (row.selected, row.complete, row.unresolved))
        if key in index or len(selected) != len(row.selected):
            raise ValueError("P737_DUPLICATE_COHORT")
        if len(complete) != len(row.complete) or len(unresolved) != len(row.unresolved):
            raise ValueError("P737_DUPLICATE_MEMBER")
        if complete & unresolved or complete | unresolved != selected:
            raise ValueError("P737_MEMBER_CONSERVATION")
        index[key] = row
    return index


@dataclass(frozen=True, slots=True)
class SimMagnitudeSample:
    key: SimComparisonKey
    fold_index: int
    event_id: str
    displacement: SimSignedFraction


def _label_index(rows: tuple[SimValidationLabel, ...]) -> dict[tuple[int, str, str, str], SimValidationLabel]:
    index = {(r.fold_index, r.label, r.role, r.event_id): r for r in rows}
    if len(index) != len(rows):
        raise ValueError("P738_DUPLICATE_LABEL")
    return index


def _samples(cohorts: tuple[SimValidationCohort, ...], labels: tuple[SimValidationLabel, ...],
             horizons: tuple[int, ...]) -> tuple[SimMagnitudeSample, ...]:
    if not horizons or tuple(sorted(set(horizons))) != horizons:
        raise ValueError("P738_HORIZONS")
    index = _label_index(labels)
    result = []
    for (fold, label, role), cohort in sorted(_cohort_index(cohorts).items()):
        for event_id in cohort.complete:
            row = index.get((fold, label, role, event_id))
            if row is None or row.state != "OBSERVED" or row.partition != "VALIDATION":
                raise ValueError("P738_INELIGIBLE_MEMBER")
            if len(row.signed_mid) != len(horizons):
                raise ValueError("P738_HORIZON_DRIFT")
            for h, value in zip(horizons, row.signed_mid, strict=True):
                if type(value) is not Decimal or not value.is_finite():
                    raise ValueError("P738_UNRESOLVED_MATCH")
                result.append(SimMagnitudeSample(SimComparisonKey(label, role, h), fold,
                                                 event_id, _signed(Fraction(value))))
    return tuple(sorted(result, key=lambda r: (r.key, r.fold_index, r.event_id)))


def _value(row: SimMagnitudeSample) -> Fraction:
    return Fraction(row.displacement.numerator, row.displacement.denominator)


def _checked_values(key: SimComparisonKey, rows: tuple[SimMagnitudeSample, ...],
                    counts: SimValidationPooledCount | None) -> tuple[Fraction, ...]:
    selected = tuple(r for r in rows if r.key == key)
    ids = {(r.fold_index, r.event_id) for r in selected}
    values = tuple(_value(r) for r in selected)
    if len(ids) != len(selected):
        raise ValueError("P739_DUPLICATE_SAMPLE")
    if counts is None:
        if values:
            raise ValueError("P739_ABSENT_WITH_SAMPLE")
        return ()
    if (counts.label, counts.role, counts.horizon) != (key.label, key.role, key.horizon):
        raise ValueError("P739_KEY_DRIFT")
    observed = (len(values), sum(v > 0 for v in values), sum(v < 0 for v in values),
                sum(v == 0 for v in values), len({r.fold_index for r in selected}))
    expected = (counts.matched, counts.positive, counts.negative, counts.flat, counts.supported_folds)
    if observed != expected:
        raise ValueError("P739_COUNT_MISMATCH")
    return values


def _mean(values: tuple[Fraction, ...]) -> SimSignedFraction | None:
    return _signed(sum(values, Fraction(0)) / len(values)) if values else None


def _median(values: tuple[Fraction, ...]) -> SimSignedFraction | None:
    if not values:
        return None
    ordered = sorted(values)
    i = len(ordered) // 2
    return _signed(ordered[i] if len(ordered) % 2 else (ordered[i-1] + ordered[i]) / 2)


@dataclass(frozen=True, slots=True)
class SimEmpiricalTail:
    minimum: SimSignedFraction
    maximum: SimSignedFraction
    lower_quartile_count: int
    lower_quartile_mean: SimSignedFraction


def _empirical_tail(values: tuple[Fraction, ...]) -> SimEmpiricalTail | None:
    if not values:
        return None
    ordered = sorted(values)
    k = (len(ordered) + 3) // 4
    return SimEmpiricalTail(_signed(ordered[0]), _signed(ordered[-1]), k,
                            _signed(sum(ordered[:k], Fraction(0)) / k))


@dataclass(frozen=True, slots=True)
class SimFoldMagnitude:
    fold_index: int
    matched: int
    mean: SimSignedFraction


def _fold_magnitude(key: SimComparisonKey, rows: tuple[SimMagnitudeSample, ...]
                    ) -> tuple[SimFoldMagnitude, ...]:
    grouped: dict[int, list[Fraction]] = {}
    for row in rows:
        if row.key == key:
            grouped.setdefault(row.fold_index, []).append(_value(row))
    return tuple(SimFoldMagnitude(i, len(v), _signed(sum(v, Fraction(0)) / len(v)))
                 for i, v in sorted(grouped.items()))


def _equal_fold_mean(rows: tuple[SimFoldMagnitude, ...]) -> SimSignedFraction | None:
    values = tuple(Fraction(r.mean.numerator, r.mean.denominator) for r in rows)
    return _mean(values)


@dataclass(frozen=True, slots=True)
class SimPeriodMagnitude:
    key: SimComparisonKey
    counts: SimValidationPooledCount | None
    mean: SimSignedFraction | None
    median: SimSignedFraction | None
    tail: SimEmpiricalTail | None
    folds: tuple[SimFoldMagnitude, ...]
    equal_fold_mean: SimSignedFraction | None


def _period_magnitude(key: SimComparisonKey, rows: tuple[SimMagnitudeSample, ...],
                      counts: SimValidationPooledCount | None) -> SimPeriodMagnitude:
    values = _checked_values(key, rows, counts)
    folds = _fold_magnitude(key, rows)
    return SimPeriodMagnitude(key, counts, _mean(values), _median(values),
                              _empirical_tail(values), folds, _equal_fold_mean(folds))


def _difference(old: SimSignedFraction | None, new: SimSignedFraction | None
                ) -> SimSignedFraction | None:
    if old is None or new is None:
        return None
    return _signed(Fraction(new.numerator, new.denominator) -
                   Fraction(old.numerator, old.denominator))


@dataclass(frozen=True, slots=True)
class SimMagnitudeComparison:
    key: SimComparisonKey
    development: SimPeriodMagnitude
    holdout: SimPeriodMagnitude
    mean_delta: SimSignedFraction | None
    median_delta: SimSignedFraction | None


def _compare_periods(old: SimPeriodMagnitude, new: SimPeriodMagnitude) -> SimMagnitudeComparison:
    if old.key != new.key:
        raise ValueError("P744_KEY_DRIFT")
    return SimMagnitudeComparison(old.key, old, new, _difference(old.mean, new.mean),
                                  _difference(old.median, new.median))


@dataclass(frozen=True, slots=True)
class SimMidMagnitudeReport:
    comparison_sha256: str
    development_samples: tuple[SimMagnitudeSample, ...]
    holdout_samples: tuple[SimMagnitudeSample, ...]
    comparisons: tuple[SimMagnitudeComparison, ...]
    receipt_sha256: str
    interpretation: str = "DESCRIPTIVE_SIGNED_MID_DISPLACEMENT_NOT_PNL_OR_CONFIDENCE"
    action: str = "NO_SIGNAL"
    parameter_selection_authorized: bool = False
    market_oos_verified: bool = False
    release_ready: bool = False


def _magnitude_verified(comparison: SimHoldoutComparison, evidence: SimHoldoutEvidence,
                        horizons: tuple[int, ...]) -> SimMidMagnitudeReport:
    old, new = evidence.development_report, evidence.holdout_report
    left = _samples(old.cohorts, old.labels, horizons)
    right = _samples(new.cohorts, new.labels, horizons)
    keys = {s.key for s in comparison.support}
    if not {r.key for r in (*left, *right)} <= keys:
        raise ValueError("P745_UNKNOWN_SAMPLE_KEY")
    rows = tuple(_compare_periods(_period_magnitude(s.key, left, s.development),
                                  _period_magnitude(s.key, right, s.holdout))
                 for s in comparison.support)
    payload = (comparison.receipt_sha256, left, right, rows)
    return SimMidMagnitudeReport(*payload, _fingerprint(("MFX:SIM:MID:MAGNITUDE:V1", payload)))


def compute_mid_magnitude(comparison: SimHoldoutComparison, evidence: SimHoldoutEvidence,
                          freeze: SimHoldoutFreeze, window: SimHoldoutWindow,
                          report: SimValidationReport, study: SimWalkForwardStudy,
                          receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                          plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                          evaluation_asof: datetime, design: SimWalkForwardPlan,
                          later: SimM5Source, holdout_inputs: tuple[SimRollingEventInputs, ...]
                          ) -> SimMidMagnitudeReport:
    verified = verify_holdout_comparison(comparison, evidence, freeze, window, report, study,
                                         receipt, archive, template, plan, inputs, evaluation_asof,
                                         design, later, holdout_inputs)
    return _magnitude_verified(verified, evidence, tuple(h.m5_count for h in design.profile.horizons))


def verify_mid_magnitude(candidate: SimMidMagnitudeReport, comparison: SimHoldoutComparison,
                         evidence: SimHoldoutEvidence, freeze: SimHoldoutFreeze,
                         window: SimHoldoutWindow, report: SimValidationReport,
                         study: SimWalkForwardStudy, receipt: object, archive: SimM5Source,
                         template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                         inputs: tuple[SimRollingEventInputs, ...], evaluation_asof: datetime,
                         design: SimWalkForwardPlan, later: SimM5Source,
                         holdout_inputs: tuple[SimRollingEventInputs, ...]) -> SimMidMagnitudeReport:
    expected = compute_mid_magnitude(comparison, evidence, freeze, window, report, study,
                                     receipt, archive, template, plan, inputs, evaluation_asof,
                                     design, later, holdout_inputs)
    if not _same_typed_receipt(candidate, expected):
        raise ValueError("P746_EXACT_MAGNITUDE_MISMATCH")
    return expected
