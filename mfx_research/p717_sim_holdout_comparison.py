"""Descriptive comparison of isolated synthetic validation periods; never a selection rule."""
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
    SimValidationReport, SimValidationLabelCoverage, SimValidationPooledCount, _ENTRY_ROLES,
)
from mfx_research.p707_sim_fixed_holdout import (
    SimHoldoutEvidence, SimHoldoutFreeze, SimHoldoutWindow, verify_holdout_evidence,
)


@dataclass(frozen=True, slots=True, order=True)
class SimComparisonKey:
    label: str
    role: str
    horizon: int


def _label_roles(rows: tuple[SimValidationLabelCoverage, ...]) -> dict[str, str]:
    roles = {}
    for row in rows:
        if row.label in roles:
            raise ValueError("P717_DUPLICATE_LABEL")
        roles[row.label] = row.role
    return roles


def _comparison_keys(development: tuple[SimValidationLabelCoverage, ...],
                     holdout: tuple[SimValidationLabelCoverage, ...],
                     horizons: tuple[int, ...]) -> tuple[SimComparisonKey, ...]:
    if not horizons or tuple(sorted(set(horizons))) != horizons:
        raise ValueError("P717_EXACT_HORIZONS")
    roles = _label_roles(development)
    for label, role in _label_roles(holdout).items():
        if roles.setdefault(label, role) != role:
            raise ValueError("P717_LABEL_ROLE_DRIFT")
    return tuple(SimComparisonKey(label, role, h)
                 for label, role in sorted(roles.items()) if role in _ENTRY_ROLES
                 for h in horizons)


def _count_index(rows: tuple[SimValidationPooledCount, ...],
                 keys: tuple[SimComparisonKey, ...]) -> dict[SimComparisonKey, SimValidationPooledCount]:
    index = {}
    allowed = set(keys)
    for row in rows:
        key = SimComparisonKey(row.label, row.role, row.horizon)
        counts = (row.selected, row.matched, row.unresolved, row.positive,
                  row.negative, row.flat, row.supported_folds)
        if (key not in allowed or key in index or any(type(v) is not int or v < 0 for v in counts)
                or row.selected != row.matched + row.unresolved
                or row.matched != row.positive + row.negative + row.flat
                or not int(row.matched > 0) <= row.supported_folds <= row.matched):
            raise ValueError("P718_EXACT_COUNT_CONSERVATION")
        index[key] = row
    return index


@dataclass(frozen=True, slots=True)
class SimComparisonSupport:
    key: SimComparisonKey
    development: SimValidationPooledCount | None
    holdout: SimValidationPooledCount | None
    development_status: str
    holdout_status: str


def _support_status(row: SimValidationPooledCount | None) -> str:
    if row is None:
        return "ABSENT"
    if row.selected == 0:
        return "EMPTY"
    return "MATCHED" if row.matched else "UNRESOLVED_ONLY"


def _support_rows(keys: tuple[SimComparisonKey, ...],
                  development: tuple[SimValidationPooledCount, ...],
                  holdout: tuple[SimValidationPooledCount, ...]) -> tuple[SimComparisonSupport, ...]:
    left, right = _count_index(development, keys), _count_index(holdout, keys)
    return tuple(SimComparisonSupport(k, left.get(k), right.get(k),
                 _support_status(left.get(k)), _support_status(right.get(k))) for k in keys)


@dataclass(frozen=True, slots=True)
class SimSignedFraction:
    numerator: int
    denominator: int


def _signed(value: Fraction) -> SimSignedFraction:
    return SimSignedFraction(value.numerator, value.denominator)


def _matched_delta(row: SimComparisonSupport) -> SimSignedFraction | None:
    old, new = row.development, row.holdout
    if old is None or new is None or not old.matched or not new.matched:
        return None
    return _signed(Fraction(new.positive, new.matched) - Fraction(old.positive, old.matched))


@dataclass(frozen=True, slots=True)
class SimComparisonBounds:
    minimum: SimSignedFraction
    maximum: SimSignedFraction
    interpretation: str = "DETERMINISTIC_MISSING_OUTCOME_BOUNDS_NOT_CONFIDENCE_INTERVAL"


def _delta_bounds(row: SimComparisonSupport) -> SimComparisonBounds | None:
    old, new = row.development, row.holdout
    if old is None or new is None or not old.selected or not new.selected:
        return None
    lower = Fraction(new.positive, new.selected) - Fraction(old.positive + old.unresolved, old.selected)
    upper = Fraction(new.positive + new.unresolved, new.selected) - Fraction(old.positive, old.selected)
    return SimComparisonBounds(_signed(lower), _signed(upper))


def _direction(row: SimValidationPooledCount | None) -> str:
    if row is None or not row.matched:
        return "UNSUPPORTED"
    if row.positive > row.negative:
        return "POSITIVE_DOMINANT"
    if row.negative > row.positive:
        return "NEGATIVE_DOMINANT"
    return "TIED"


@dataclass(frozen=True, slots=True)
class SimComparisonDirection:
    key: SimComparisonKey
    development: str
    holdout: str
    transition: str


def _direction_transition(row: SimComparisonSupport) -> SimComparisonDirection:
    old, new = _direction(row.development), _direction(row.holdout)
    if "UNSUPPORTED" in (old, new):
        transition = "NOT_COMPARABLE"
    elif old == new:
        transition = "UNCHANGED"
    elif "TIED" in (old, new):
        transition = "TIE_TRANSITION"
    else:
        transition = "REVERSED"
    return SimComparisonDirection(row.key, old, new, transition)


@dataclass(frozen=True, slots=True)
class SimComparisonCoverage:
    label: str
    role: str
    development: SimValidationLabelCoverage | None
    holdout: SimValidationLabelCoverage | None
    observed_fraction_delta: SimSignedFraction | None


def _checked_coverage(rows: tuple[SimValidationLabelCoverage, ...], total: int
                      ) -> dict[str, SimValidationLabelCoverage]:
    _label_roles(rows)
    for row in rows:
        if (row.total_events != total or row.present + row.absent != total
                or not 0 <= row.observed <= row.present <= total or row.absent < 0
                or sum(n for _, n in row.partition_counts) != row.present
                or any(n < 0 for _, n in row.partition_counts)):
            raise ValueError("P723_COVERAGE_CONSERVATION")
    return {r.label: r for r in rows}


def _coverage_comparison(development: tuple[SimValidationLabelCoverage, ...],
                         holdout: tuple[SimValidationLabelCoverage, ...],
                         development_total: int, holdout_total: int) -> tuple[SimComparisonCoverage, ...]:
    left = _checked_coverage(development, development_total)
    right = _checked_coverage(holdout, holdout_total)
    result = []
    for label in sorted(left.keys() | right.keys()):
        old, new = left.get(label), right.get(label)
        if old is not None and new is not None and old.role != new.role:
            raise ValueError("P723_ROLE_DRIFT")
        role = (old if old is not None else new).role
        delta = None
        if old is not None and new is not None and development_total and holdout_total:
            delta = _signed(Fraction(new.observed, holdout_total) - Fraction(old.observed, development_total))
        result.append(SimComparisonCoverage(label, role, old, new, delta))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SimComparisonCohortSupport:
    label: str
    role: str
    horizons: tuple[int, ...]
    development_counts: tuple[int, int, int] | None
    holdout_counts: tuple[int, int, int] | None


def _cohort_counts(rows: tuple[SimValidationPooledCount | None, ...]
                   ) -> tuple[int, int, int] | None:
    if all(r is None for r in rows):
        return None
    if any(r is None for r in rows):
        raise ValueError("P724_PARTIAL_HORIZON_SUPPORT")
    counts = {(r.selected, r.matched, r.unresolved) for r in rows if r is not None}
    if len(counts) != 1:
        raise ValueError("P724_JOINT_COHORT_DENOMINATOR_DRIFT")
    return next(iter(counts))


def _joint_support(rows: tuple[SimComparisonSupport, ...]
                   ) -> tuple[SimComparisonCohortSupport, ...]:
    groups: dict[tuple[str, str], list[SimComparisonSupport]] = {}
    for row in rows:
        groups.setdefault((row.key.label, row.key.role), []).append(row)
    result = []
    for (label, role), group in sorted(groups.items()):
        ordered = sorted(group, key=lambda r: r.key.horizon)
        horizons = tuple(r.key.horizon for r in ordered)
        if len(horizons) != len(set(horizons)):
            raise ValueError("P724_DUPLICATE_HORIZON")
        result.append(SimComparisonCohortSupport(label, role, horizons,
                      _cohort_counts(tuple(r.development for r in ordered)),
                      _cohort_counts(tuple(r.holdout for r in ordered))))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SimHoldoutComparison:
    evidence_sha256: str
    support: tuple[SimComparisonSupport, ...]
    matched_deltas: tuple[SimSignedFraction | None, ...]
    unresolved_delta_bounds: tuple[SimComparisonBounds | None, ...]
    directions: tuple[SimComparisonDirection, ...]
    coverage: tuple[SimComparisonCoverage, ...]
    joint_support: tuple[SimComparisonCohortSupport, ...]
    receipt_sha256: str
    interpretation: str = "DESCRIPTIVE_SYNTHETIC_MID_ONLY"
    action: str = "NO_SIGNAL"
    parameter_selection_authorized: bool = False
    human_nonexposure_verified: bool = False
    market_oos_verified: bool = False
    release_ready: bool = False


def _compare_verified(evidence: SimHoldoutEvidence, horizons: tuple[int, ...]) -> SimHoldoutComparison:
    old, new = evidence.development_report, evidence.holdout_report
    keys = _comparison_keys(old.coverage, new.coverage, horizons)
    support = _support_rows(keys, old.pooled, new.pooled)
    payload = (evidence.receipt_sha256, support, tuple(_matched_delta(r) for r in support),
               tuple(_delta_bounds(r) for r in support),
               tuple(_direction_transition(r) for r in support),
               _coverage_comparison(old.coverage, new.coverage, len(old.events), len(new.events)),
               _joint_support(support))
    return SimHoldoutComparison(*payload, _fingerprint(("MFX:SIM:HOLDOUT:COMPARISON:V1", payload)))


def compute_holdout_comparison(evidence: SimHoldoutEvidence, freeze: SimHoldoutFreeze,
                               window: SimHoldoutWindow, report: SimValidationReport,
                               study: SimWalkForwardStudy, receipt: object, archive: SimM5Source,
                               template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                               inputs: tuple[SimRollingEventInputs, ...], evaluation_asof: datetime,
                               design: SimWalkForwardPlan, later: SimM5Source,
                               holdout_inputs: tuple[SimRollingEventInputs, ...]
                               ) -> SimHoldoutComparison:
    verified = verify_holdout_evidence(evidence, freeze, window, report, study, receipt, archive,
                                       template, plan, inputs, evaluation_asof, design, later,
                                       holdout_inputs)
    return _compare_verified(verified, tuple(h.m5_count for h in design.profile.horizons))


def verify_holdout_comparison(candidate: SimHoldoutComparison, evidence: SimHoldoutEvidence,
                              freeze: SimHoldoutFreeze, window: SimHoldoutWindow,
                              report: SimValidationReport, study: SimWalkForwardStudy,
                              receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                              plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                              evaluation_asof: datetime, design: SimWalkForwardPlan,
                              later: SimM5Source, holdout_inputs: tuple[SimRollingEventInputs, ...]
                              ) -> SimHoldoutComparison:
    expected = compute_holdout_comparison(evidence, freeze, window, report, study, receipt, archive,
                                          template, plan, inputs, evaluation_asof, design, later,
                                          holdout_inputs)
    if not _same_typed_receipt(candidate, expected):
        raise ValueError("P726_EXACT_COMPARISON_MISMATCH")
    return expected
