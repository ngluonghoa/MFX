"""Exhaustive development-fold deletion sensitivity; fixed holdout, no tuning."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from fractions import Fraction

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p607_sim_m5_source import SimM5Source
from mfx_research.p637_sim_rolling_recipe_schedule import SimRollingRecipeTemplate
from mfx_research.p647_sim_rolling_schedule_plan import SimRollingWindowPlan, SimRollingEventInputs
from mfx_research.p687_sim_walk_forward import SimWalkForwardPlan, SimWalkForwardStudy
from mfx_research.p697_sim_walk_validation_report import (
    SimValidationReport, SimValidationFoldCount, SimValidationPooledCount, _pool_counts,
)
from mfx_research.p707_sim_fixed_holdout import (
    SimHoldoutEvidence, SimHoldoutFreeze, SimHoldoutWindow,
)
from mfx_research.p717_sim_holdout_comparison import (
    SimComparisonKey, SimComparisonSupport, SimSignedFraction, SimComparisonBounds,
    SimComparisonDirection, SimHoldoutComparison, _support_status, _matched_delta,
    _delta_bounds, _direction_transition, _signed, verify_holdout_comparison,
)


def _inventory(keys: tuple[SimComparisonKey, ...], fold_count: int
               ) -> tuple[tuple[SimComparisonKey, int], ...]:
    if type(fold_count) is not int or not 1 <= fold_count <= 16:
        raise ValueError("P727_EXACT_FOLD_COUNT")
    if len(set(keys)) != len(keys):
        raise ValueError("P727_DUPLICATE_KEY")
    return tuple((key, i) for key in sorted(keys) for i in range(fold_count))



def _checked_fold_index(support: tuple[SimComparisonSupport, ...],
                        rows: tuple[SimValidationFoldCount, ...], fold_count: int
                        ) -> dict[tuple[SimComparisonKey, int], SimValidationFoldCount]:
    keys = tuple(s.key for s in support)
    allowed = set(_inventory(keys, fold_count))
    index = {}
    for row in rows:
        key = (SimComparisonKey(row.label, row.role, row.horizon), row.fold_index)
        counts = (row.selected, row.matched, row.unresolved, row.positive, row.negative, row.flat)
        if type(row.fold_index) is not int or key not in allowed or key in index:
            raise ValueError("P728_FOLD_IDENTITY")
        if any(type(v) is not int or v < 0 for v in counts):
            raise ValueError("P728_EXACT_COUNTS")
        index[key] = row
    expected = tuple(s.development for s in sorted(support, key=lambda s: s.key)
                     if s.development is not None)
    if not _same_typed_receipt(_pool_counts(rows), expected):
        raise ValueError("P728_POOLED_RECONCILIATION")
    return index



def _remaining(key: SimComparisonKey, omitted: int,
               index: dict[tuple[SimComparisonKey, int], SimValidationFoldCount]
               ) -> SimValidationPooledCount | None:
    retained = tuple(row for (k, i), row in sorted(index.items())
                     if k == key and i != omitted)
    pooled = _pool_counts(retained)
    return pooled[0] if pooled else None


@dataclass(frozen=True, slots=True)
class SimFoldDeletionSupport:
    key: SimComparisonKey
    omitted_fold: int
    omitted_present: bool
    comparison: SimComparisonSupport


def _deletion_support(support: tuple[SimComparisonSupport, ...],
                      rows: tuple[SimValidationFoldCount, ...], fold_count: int
                      ) -> tuple[SimFoldDeletionSupport, ...]:
    index = _checked_fold_index(support, rows, fold_count)
    by_key = {s.key: s for s in support}
    result = []
    for key, omitted in _inventory(tuple(by_key), fold_count):
        old, new = _remaining(key, omitted, index), by_key[key].holdout
        comparison = SimComparisonSupport(key, old, new, _support_status(old), _support_status(new))
        result.append(SimFoldDeletionSupport(key, omitted, (key, omitted) in index, comparison))
    return tuple(result)



@dataclass(frozen=True, slots=True)
class SimFoldDeletionDelta:
    key: SimComparisonKey
    omitted_fold: int
    matched_delta: SimSignedFraction | None


def _deletion_deltas(rows: tuple[SimFoldDeletionSupport, ...]
                     ) -> tuple[SimFoldDeletionDelta, ...]:
    return tuple(SimFoldDeletionDelta(r.key, r.omitted_fold, _matched_delta(r.comparison))
                 for r in rows)



@dataclass(frozen=True, slots=True)
class SimFoldDeletionBounds:
    key: SimComparisonKey
    omitted_fold: int
    bounds: SimComparisonBounds | None


def _deletion_bounds(rows: tuple[SimFoldDeletionSupport, ...]
                     ) -> tuple[SimFoldDeletionBounds, ...]:
    return tuple(SimFoldDeletionBounds(r.key, r.omitted_fold, _delta_bounds(r.comparison))
                 for r in rows)



@dataclass(frozen=True, slots=True)
class SimFoldDeletionDirection:
    key: SimComparisonKey
    omitted_fold: int
    direction: SimComparisonDirection


def _deletion_directions(rows: tuple[SimFoldDeletionSupport, ...]
                         ) -> tuple[SimFoldDeletionDirection, ...]:
    return tuple(SimFoldDeletionDirection(r.key, r.omitted_fold, _direction_transition(r.comparison))
                 for r in rows)



@dataclass(frozen=True, slots=True)
class SimFoldDeletionEnvelope:
    key: SimComparisonKey
    defined: int
    undefined: int
    minimum: SimSignedFraction | None
    maximum: SimSignedFraction | None


def _envelopes(rows: tuple[SimFoldDeletionDelta, ...], keys: tuple[SimComparisonKey, ...],
               fold_count: int) -> tuple[SimFoldDeletionEnvelope, ...]:
    if tuple((r.key, r.omitted_fold) for r in rows) != _inventory(keys, fold_count):
        raise ValueError("P733_INCOMPLETE_DELETION_CENSUS")
    result = []
    for key in sorted(keys):
        values = tuple(Fraction(r.matched_delta.numerator, r.matched_delta.denominator)
                       for r in rows if r.key == key and r.matched_delta is not None)
        low = _signed(min(values)) if values else None
        high = _signed(max(values)) if values else None
        result.append(SimFoldDeletionEnvelope(key, len(values), fold_count-len(values), low, high))
    return tuple(result)



@dataclass(frozen=True, slots=True)
class SimFoldDeletionStability:
    key: SimComparisonKey
    full_delta: SimSignedFraction | None
    support_lost_folds: tuple[int, ...]
    sign_changed_folds: tuple[int, ...]
    status: str


def _sign(value: SimSignedFraction) -> int:
    return (value.numerator > 0) - (value.numerator < 0)


def _stability(support: tuple[SimComparisonSupport, ...],
               rows: tuple[SimFoldDeletionDelta, ...], fold_count: int
               ) -> tuple[SimFoldDeletionStability, ...]:
    keys = tuple(s.key for s in support)
    if tuple((r.key, r.omitted_fold) for r in rows) != _inventory(keys, fold_count):
        raise ValueError("P734_INCOMPLETE_DELETION_CENSUS")
    result = []
    for s in sorted(support, key=lambda s: s.key):
        full = _matched_delta(s)
        lost = tuple(r.omitted_fold for r in rows if r.key == s.key and r.matched_delta is None)
        changed = tuple(r.omitted_fold for r in rows if r.key == s.key
                        and r.matched_delta is not None and full is not None
                        and _sign(r.matched_delta) != _sign(full))
        if full is None:
            status = "BASELINE_UNSUPPORTED"
        elif lost:
            status = "INCOMPLETE_SUPPORT"
        elif changed:
            status = "SIGN_SENSITIVE"
        else:
            status = "SIGN_INVARIANT"
        result.append(SimFoldDeletionStability(s.key, full, lost, changed, status))
    return tuple(result)



@dataclass(frozen=True, slots=True)
class SimFoldSensitivity:
    comparison_sha256: str
    fold_count: int
    support: tuple[SimFoldDeletionSupport, ...]
    deltas: tuple[SimFoldDeletionDelta, ...]
    bounds: tuple[SimFoldDeletionBounds, ...]
    directions: tuple[SimFoldDeletionDirection, ...]
    envelopes: tuple[SimFoldDeletionEnvelope, ...]
    stability: tuple[SimFoldDeletionStability, ...]
    receipt_sha256: str
    interpretation: str = "EXHAUSTIVE_SIM_DELETION_NOT_CONFIDENCE_INTERVAL"
    action: str = "NO_SIGNAL"
    parameter_selection_authorized: bool = False
    market_oos_verified: bool = False
    release_ready: bool = False


def _sensitivity_verified(candidate: SimHoldoutComparison, report: SimValidationReport,
                          fold_count: int) -> SimFoldSensitivity:
    rows = _deletion_support(candidate.support, report.fold_counts, fold_count)
    deltas = _deletion_deltas(rows)
    keys = tuple(s.key for s in candidate.support)
    payload = (candidate.receipt_sha256, fold_count, rows, deltas, _deletion_bounds(rows),
               _deletion_directions(rows), _envelopes(deltas, keys, fold_count),
               _stability(candidate.support, deltas, fold_count))
    return SimFoldSensitivity(*payload, _fingerprint(("MFX:SIM:FOLD:DELETION:V1", payload)))


def compute_fold_sensitivity(candidate: SimHoldoutComparison, evidence: SimHoldoutEvidence,
                             freeze: SimHoldoutFreeze, window: SimHoldoutWindow,
                             report: SimValidationReport, study: SimWalkForwardStudy,
                             receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                             plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                             evaluation_asof: datetime, design: SimWalkForwardPlan,
                             later: SimM5Source, holdout_inputs: tuple[SimRollingEventInputs, ...]
                             ) -> SimFoldSensitivity:
    verified = verify_holdout_comparison(candidate, evidence, freeze, window, report, study,
                                         receipt, archive, template, plan, inputs, evaluation_asof,
                                         design, later, holdout_inputs)
    return _sensitivity_verified(verified, evidence.development_report, len(design.windows))



def verify_fold_sensitivity(candidate: SimFoldSensitivity, comparison: SimHoldoutComparison,
                            evidence: SimHoldoutEvidence, freeze: SimHoldoutFreeze,
                            window: SimHoldoutWindow, report: SimValidationReport,
                            study: SimWalkForwardStudy, receipt: object, archive: SimM5Source,
                            template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                            inputs: tuple[SimRollingEventInputs, ...], evaluation_asof: datetime,
                            design: SimWalkForwardPlan, later: SimM5Source,
                            holdout_inputs: tuple[SimRollingEventInputs, ...]) -> SimFoldSensitivity:
    expected = compute_fold_sensitivity(comparison, evidence, freeze, window, report, study,
                                        receipt, archive, template, plan, inputs, evaluation_asof,
                                        design, later, holdout_inputs)
    if not _same_typed_receipt(candidate, expected):
        raise ValueError("P736_EXACT_SENSITIVITY_MISMATCH")
    return expected
