"""Integrated fixed-holdout SIM evidence with explicit support and overlap caveats."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p607_sim_m5_source import SimM5Source
from mfx_research.p637_sim_rolling_recipe_schedule import SimRollingRecipeTemplate
from mfx_research.p647_sim_rolling_schedule_plan import SimRollingWindowPlan, SimRollingEventInputs
from mfx_research.p687_sim_walk_forward import SimWalkForwardPlan, SimWalkForwardStudy
from mfx_research.p697_sim_walk_validation_report import SimValidationReport
from mfx_research.p707_sim_fixed_holdout import SimHoldoutEvidence, SimHoldoutFreeze, SimHoldoutWindow
from mfx_research.p717_sim_holdout_comparison import (
    SimComparisonKey, SimHoldoutComparison, SimComparisonSupport, SimSignedFraction,
    SimComparisonBounds, SimComparisonDirection, compute_holdout_comparison,
)
from mfx_research.p727_sim_fold_sensitivity import (
    SimFoldSensitivity, SimFoldDeletionEnvelope, SimFoldDeletionStability, _sensitivity_verified,
)
from mfx_research.p737_sim_mid_magnitude import (
    SimMidMagnitudeReport, SimMagnitudeSample, SimMagnitudeComparison, _magnitude_verified,
)
from mfx_research.p747_sim_cross_label_overlap import (
    SimCrossLabelOverlapReport, SimPeriodOverlap, SimOverlapLabel, _overlap_verified,
)


def _require_inventory(keys: tuple[SimComparisonKey, ...],
                       inventories: tuple[tuple[SimComparisonKey, ...], ...]) -> None:
    if tuple(sorted(set(keys))) != keys:
        raise ValueError("P757_NONCANONICAL_KEYS")
    if any(rows != keys for rows in inventories):
        raise ValueError("P757_INCOMPLETE_OR_REORDERED_EVIDENCE")


def _aligned_keys(comparison: SimHoldoutComparison, sensitivity: SimFoldSensitivity,
                  magnitude: SimMidMagnitudeReport, overlap: SimCrossLabelOverlapReport
                  ) -> tuple[SimComparisonKey, ...]:
    if any(r.comparison_sha256 != comparison.receipt_sha256 for r in
           (sensitivity, magnitude, overlap)):
        raise ValueError("P757_COMPARISON_BINDING")
    keys = tuple(r.key for r in comparison.support)
    _require_inventory(keys, (tuple(r.key for r in sensitivity.envelopes),
                              tuple(r.key for r in sensitivity.stability),
                              tuple(r.key for r in magnitude.comparisons)))
    return keys


def _match_members(samples: tuple[SimMagnitudeSample, ...], period: SimPeriodOverlap,
                   horizons: tuple[int, ...]) -> None:
    if not horizons or tuple(sorted(set(horizons))) != horizons:
        raise ValueError("P758_HORIZON_INVENTORY")
    expected = {(SimComparisonKey(r.label.label, r.label.role, h), r.fold_index, r.event_id)
                for r in period.members if r.complete for h in horizons}
    actual = {(r.key, r.fold_index, r.event_id) for r in samples}
    if actual != expected or len(actual) != len(samples):
        raise ValueError("P758_COMPLETE_MEMBER_MISMATCH")


@dataclass(frozen=True, slots=True)
class SimLabelComponentExposure:
    label: SimOverlapLabel
    selected: int
    complete: int
    shared_component_selected: int
    shared_component_complete: int
    components_touched: int


def _component_exposure(label: SimOverlapLabel, period: SimPeriodOverlap
                        ) -> SimLabelComponentExposure:
    selected = {r.event_id for r in period.members if r.label == label}
    complete = {r.event_id for r in period.members if r.label == label and r.complete}
    shared = {i for c in period.components if len(c.event_ids) > 1 for i in c.event_ids}
    touched = sum(bool(selected.intersection(c.event_ids)) for c in period.components)
    return SimLabelComponentExposure(label, len(selected), len(complete),
                                     len(selected & shared), len(complete & shared), touched)


@dataclass(frozen=True, slots=True)
class SimLabelCollisionExposure:
    label: SimOverlapLabel
    multi_label_selected: int
    multi_label_complete: int
    opposing_selected: int
    opposing_complete: int


def _collision_exposure(label: SimOverlapLabel, period: SimPeriodOverlap
                        ) -> SimLabelCollisionExposure:
    selected = tuple(r for r in period.opportunities if label in r.selected_labels)
    complete = tuple(r for r in period.opportunities if label in r.complete_labels)
    return SimLabelCollisionExposure(
        label, sum(len(r.selected_labels) > 1 for r in selected),
        sum(len(r.complete_labels) > 1 for r in complete),
        sum(len({x.role for x in r.selected_labels}) > 1 for r in selected),
        sum(len({x.role for x in r.complete_labels}) > 1 for r in complete))


def _direction_sign(value: SimSignedFraction) -> int:
    return (value.numerator > 0) - (value.numerator < 0)


def _metric_relation(delta: SimSignedFraction | None, magnitude: SimSignedFraction | None) -> str:
    if delta is None or magnitude is None:
        return "UNSUPPORTED"
    if _direction_sign(delta) == _direction_sign(magnitude):
        return "SAME_SIGN"
    if not delta.numerator or not magnitude.numerator:
        return "ZERO_VERSUS_NONZERO"
    return "OPPOSITE_SIGNS"


def _support_caveats(support: SimComparisonSupport, stability: SimFoldDeletionStability
                     ) -> tuple[str, ...]:
    flags = []
    for period, counts, status in (("DEVELOPMENT", support.development, support.development_status),
                                   ("HOLDOUT", support.holdout, support.holdout_status)):
        if status != "MATCHED":
            flags.append(period + "_" + status)
        if counts is not None and counts.unresolved:
            flags.append(period + "_HAS_UNRESOLVED")
    if stability.status != "SIGN_INVARIANT":
        flags.append("DELETION_" + stability.status)
    return tuple(flags)


@dataclass(frozen=True, slots=True)
class SimIntegratedKeyRow:
    key: SimComparisonKey
    support: SimComparisonSupport
    frequency_delta: SimSignedFraction | None
    unresolved_bounds: SimComparisonBounds | None
    direction: SimComparisonDirection
    deletion_envelope: SimFoldDeletionEnvelope
    deletion_stability: SimFoldDeletionStability
    magnitude: SimMagnitudeComparison
    frequency_mean_relation: str
    frequency_median_relation: str
    support_caveats: tuple[str, ...]


def _integrated_rows(comparison: SimHoldoutComparison, sensitivity: SimFoldSensitivity,
                     magnitude: SimMidMagnitudeReport) -> tuple[SimIntegratedKeyRow, ...]:
    rows = []
    for support, delta, bounds, direction, envelope, stability, mag in zip(
            comparison.support, comparison.matched_deltas, comparison.unresolved_delta_bounds,
            comparison.directions, sensitivity.envelopes, sensitivity.stability,
            magnitude.comparisons, strict=True):
        if not (support.key == direction.key == envelope.key == stability.key == mag.key):
            raise ValueError("P763_KEY_ALIGNMENT")
        if not _same_typed_receipt((support.development, support.holdout, delta),
                                   (mag.development.counts, mag.holdout.counts, stability.full_delta)):
            raise ValueError("P763_CROSS_REPORT_COUNT_OR_DELTA_DRIFT")
        rows.append(SimIntegratedKeyRow(support.key, support, delta, bounds, direction,
                                       envelope, stability, mag, _metric_relation(delta, mag.mean_delta),
                                       _metric_relation(delta, mag.median_delta),
                                       _support_caveats(support, stability)))
    return tuple(rows)


@dataclass(frozen=True, slots=True)
class SimIntegratedLabelRow:
    label: SimOverlapLabel
    development_components: SimLabelComponentExposure
    holdout_components: SimLabelComponentExposure
    development_collisions: SimLabelCollisionExposure
    holdout_collisions: SimLabelCollisionExposure


def _label_rows(comparison: SimHoldoutComparison, overlap: SimCrossLabelOverlapReport
                ) -> tuple[SimIntegratedLabelRow, ...]:
    rows = []
    for support in comparison.joint_support:
        label = SimOverlapLabel(support.label, support.role)
        old, new = _component_exposure(label, overlap.development), _component_exposure(label, overlap.holdout)
        for exposure, counts in ((old, support.development_counts), (new, support.holdout_counts)):
            observed = (exposure.selected, exposure.complete, exposure.selected-exposure.complete)
            if observed != (counts if counts is not None else (0, 0, 0)):
                raise ValueError("P764_LABEL_COUNT_DRIFT")
        rows.append(SimIntegratedLabelRow(label, old, new,
                                         _collision_exposure(label, overlap.development),
                                         _collision_exposure(label, overlap.holdout)))
    return tuple(rows)


@dataclass(frozen=True, slots=True)
class SimIntegratedValidation:
    evidence_sha256: str
    comparison: SimHoldoutComparison
    sensitivity: SimFoldSensitivity
    magnitude: SimMidMagnitudeReport
    overlap: SimCrossLabelOverlapReport
    key_rows: tuple[SimIntegratedKeyRow, ...]
    label_rows: tuple[SimIntegratedLabelRow, ...]
    receipt_sha256: str
    scope: str = "FIXED_SYNTHETIC_HOLDOUT_DESCRIPTIVE_ONLY_NO_RANKING"
    action: str = "NO_SIGNAL"
    parameter_selection_authorized: bool = False
    market_oos_verified: bool = False
    release_ready: bool = False


def _integrate(comparison: SimHoldoutComparison, sensitivity: SimFoldSensitivity,
               magnitude: SimMidMagnitudeReport, overlap: SimCrossLabelOverlapReport,
               horizons: tuple[int, ...]) -> SimIntegratedValidation:
    _aligned_keys(comparison, sensitivity, magnitude, overlap)
    _match_members(magnitude.development_samples, overlap.development, horizons)
    _match_members(magnitude.holdout_samples, overlap.holdout, horizons)
    if overlap.longest_horizon != horizons[-1]:
        raise ValueError("P765_HORIZON_MISMATCH")
    payload = (comparison.evidence_sha256, comparison, sensitivity, magnitude, overlap,
               _integrated_rows(comparison, sensitivity, magnitude), _label_rows(comparison, overlap))
    return SimIntegratedValidation(*payload, _fingerprint(("MFX:SIM:INTEGRATED:V1", payload)))


def compute_integrated_validation(evidence: SimHoldoutEvidence, freeze: SimHoldoutFreeze,
                                  window: SimHoldoutWindow, report: SimValidationReport,
                                  study: SimWalkForwardStudy, receipt: object, archive: SimM5Source,
                                  template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                                  inputs: tuple[SimRollingEventInputs, ...], evaluation_asof: datetime,
                                  design: SimWalkForwardPlan, later: SimM5Source,
                                  holdout_inputs: tuple[SimRollingEventInputs, ...]
                                  ) -> SimIntegratedValidation:
    comparison = compute_holdout_comparison(evidence, freeze, window, report, study,
                                            receipt, archive, template, plan, inputs, evaluation_asof,
                                            design, later, holdout_inputs)
    horizons = tuple(h.m5_count for h in design.profile.horizons)
    sensitivity = _sensitivity_verified(comparison, evidence.development_report, len(design.windows))
    magnitude = _magnitude_verified(comparison, evidence, horizons)
    overlap = _overlap_verified(comparison, evidence, horizons[-1])
    return _integrate(comparison, sensitivity, magnitude, overlap, horizons)


def verify_integrated_validation(candidate: SimIntegratedValidation, evidence: SimHoldoutEvidence,
                                 freeze: SimHoldoutFreeze, window: SimHoldoutWindow,
                                 report: SimValidationReport, study: SimWalkForwardStudy,
                                 receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                                 plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                                 evaluation_asof: datetime, design: SimWalkForwardPlan,
                                 later: SimM5Source, holdout_inputs: tuple[SimRollingEventInputs, ...]
                                 ) -> SimIntegratedValidation:
    expected = compute_integrated_validation(evidence, freeze, window, report, study, receipt, archive,
                                             template, plan, inputs, evaluation_asof, design, later,
                                             holdout_inputs)
    if not _same_typed_receipt(candidate, expected):
        raise ValueError("P766_EXACT_INTEGRATED_MISMATCH")
    return expected
