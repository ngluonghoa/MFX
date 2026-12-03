"""Cross-label validation overlap on frozen SIM events; no independence claims."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction
from itertools import combinations

from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p527_sim_catalog_suite import _fingerprint
from mfx_research.p607_sim_m5_source import SimM5Source
from mfx_research.p637_sim_rolling_recipe_schedule import SimRollingRecipeTemplate
from mfx_research.p647_sim_rolling_schedule_plan import SimRollingWindowPlan, SimRollingEventInputs
from mfx_research.p687_sim_walk_forward import SimWalkForwardPlan, SimWalkForwardStudy
from mfx_research.p697_sim_walk_validation_report import (
    SimValidationReport, SimValidationEvent, SimValidationCohort, _ENTRY_ROLES,
)
from mfx_research.p707_sim_fixed_holdout import SimHoldoutEvidence, SimHoldoutFreeze, SimHoldoutWindow
from mfx_research.p717_sim_holdout_comparison import (
    SimHoldoutComparison, SimComparisonCohortSupport, SimSignedFraction, _signed, verify_holdout_comparison,
)
from mfx_research.p737_sim_mid_magnitude import _cohort_index


@dataclass(frozen=True, slots=True, order=True)
class SimOverlapLabel:
    label: str
    role: str


@dataclass(frozen=True, slots=True)
class SimOverlapMember:
    label: SimOverlapLabel
    fold_index: int
    event_id: str
    decision: datetime
    complete: bool


def _members(events: tuple[SimValidationEvent, ...], cohorts: tuple[SimValidationCohort, ...]
             ) -> tuple[SimOverlapMember, ...]:
    indexed = {e.event_id: e for e in events}
    if len(indexed) != len(events):
        raise ValueError("P747_DUPLICATE_EVENT")
    result = []
    for (fold, label, role), cohort in sorted(_cohort_index(cohorts).items()):
        if role not in _ENTRY_ROLES:
            raise ValueError("P747_NONENTRY_COHORT")
        for identity in cohort.selected:
            event = indexed.get(identity)
            if event is None or event.fold_index != fold:
                raise ValueError("P747_MEMBER_EVENT_DRIFT")
            result.append(SimOverlapMember(SimOverlapLabel(label, role), fold, identity,
                                           event.decision, identity in cohort.complete))
    return tuple(sorted(result, key=lambda r: (r.decision, r.event_id, r.label)))


@dataclass(frozen=True, slots=True)
class SimUniqueOpportunity:
    event_id: str
    fold_index: int
    decision: datetime
    selected_labels: tuple[SimOverlapLabel, ...]
    complete_labels: tuple[SimOverlapLabel, ...]


def _opportunities(members: tuple[SimOverlapMember, ...]) -> tuple[SimUniqueOpportunity, ...]:
    grouped: dict[str, list[SimOverlapMember]] = {}
    for row in members:
        grouped.setdefault(row.event_id, []).append(row)
    result = []
    for identity, group in grouped.items():
        clocks = {(r.fold_index, r.decision) for r in group}
        labels = tuple(sorted(r.label for r in group))
        if len(clocks) != 1 or len(labels) != len(set(labels)):
            raise ValueError("P748_EVENT_COLLISION")
        fold, decision = next(iter(clocks))
        complete = tuple(sorted(r.label for r in group if r.complete))
        result.append(SimUniqueOpportunity(identity, fold, decision, labels, complete))
    return tuple(sorted(result, key=lambda r: (r.decision, r.event_id)))


def _label_inventory(support: tuple[SimComparisonCohortSupport, ...]
                     ) -> tuple[SimOverlapLabel, ...]:
    labels = tuple(SimOverlapLabel(r.label, r.role) for r in support)
    if len({r.label for r in labels}) != len(labels):
        raise ValueError("P749_LABEL_ROLE_DRIFT")
    if any(r.role not in _ENTRY_ROLES for r in labels):
        raise ValueError("P749_NONENTRY_LABEL")
    return tuple(sorted(labels))


def _pair_inventory(labels: tuple[SimOverlapLabel, ...]
                    ) -> tuple[tuple[SimOverlapLabel, SimOverlapLabel], ...]:
    if len(set(labels)) != len(labels):
        raise ValueError("P749_DUPLICATE_LABEL")
    return tuple(combinations(sorted(labels), 2))


@dataclass(frozen=True, slots=True)
class SimPairOverlap:
    left: SimOverlapLabel
    right: SimOverlapLabel
    shared_selected: int
    union_selected: int
    shared_complete: int
    union_complete: int
    selected_jaccard: SimSignedFraction | None
    complete_jaccard: SimSignedFraction | None


def _jaccard(left: set[str], right: set[str]) -> SimSignedFraction | None:
    union = left | right
    return _signed(Fraction(len(left & right), len(union))) if union else None


def _pair_overlap(labels: tuple[SimOverlapLabel, ...], members: tuple[SimOverlapMember, ...]
                  ) -> tuple[SimPairOverlap, ...]:
    selected: dict[SimOverlapLabel, set[str]] = {label: set() for label in labels}
    complete: dict[SimOverlapLabel, set[str]] = {label: set() for label in labels}
    for r in members:
        if r.label not in selected or r.event_id in selected[r.label]:
            raise ValueError("P750_MEMBER_IDENTITY")
        selected[r.label].add(r.event_id)
        if r.complete:
            complete[r.label].add(r.event_id)
    result = []
    for a, b in _pair_inventory(labels):
        x, y, p, q = selected[a], selected[b], complete[a], complete[b]
        result.append(SimPairOverlap(a, b, len(x & y), len(x | y), len(p & q), len(p | q),
                                    _jaccard(x, y), _jaccard(p, q)))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SimRoleCollision:
    event_id: str
    selected_role: str
    complete_role: str


def _role_state(labels: tuple[SimOverlapLabel, ...]) -> str:
    roles = {r.role for r in labels}
    if not roles:
        return "NONE"
    if len(roles) > 1:
        return "OPPOSING"
    return "LONG_ONLY" if "ENTRY_LONG_CANDIDATE" in roles else "SHORT_ONLY"


def _role_collisions(rows: tuple[SimUniqueOpportunity, ...]) -> tuple[SimRoleCollision, ...]:
    return tuple(SimRoleCollision(r.event_id, _role_state(r.selected_labels),
                                  _role_state(r.complete_labels)) for r in rows)


@dataclass(frozen=True, slots=True)
class SimOverlapComponent:
    start: datetime
    end: datetime
    event_ids: tuple[str, ...]


def _components(events: tuple[SimUniqueOpportunity, ...], horizon: int
                ) -> tuple[SimOverlapComponent, ...]:
    if type(horizon) is not int or horizon <= 0:
        raise ValueError("P752_POSITIVE_HORIZON")
    if len({r.event_id for r in events}) != len(events):
        raise ValueError("P752_DUPLICATE_OPPORTUNITY")
    span = timedelta(minutes=5 * horizon)
    result: list[SimOverlapComponent] = []
    for row in sorted(events, key=lambda r: (r.decision, r.event_id)):
        end = row.decision + span
        if result and row.decision < result[-1].end:
            old = result[-1]
            result[-1] = SimOverlapComponent(old.start, max(old.end, end),
                                             (*old.event_ids, row.event_id))
        else:
            result.append(SimOverlapComponent(row.decision, end, (row.event_id,)))
    return tuple(result)


@dataclass(frozen=True, slots=True)
class SimOpportunityConcentration:
    selected_members: int
    complete_members: int
    unique_selected: int
    unique_complete: int
    multi_label_events: int
    opposing_selected_events: int
    component_count: int
    largest_component: int
    interpretation: str = "OVERLAPPING_BAR_WINDOWS_NOT_INDEPENDENT_SAMPLES"


def _concentration(events: tuple[SimUniqueOpportunity, ...],
                   components: tuple[SimOverlapComponent, ...]) -> SimOpportunityConcentration:
    ids = tuple(i for c in components for i in c.event_ids)
    if len(ids) != len(set(ids)) or set(ids) != {e.event_id for e in events}:
        raise ValueError("P753_COMPONENT_CENSUS")
    return SimOpportunityConcentration(
        sum(len(r.selected_labels) for r in events), sum(len(r.complete_labels) for r in events),
        len(events), sum(bool(r.complete_labels) for r in events),
        sum(len(r.selected_labels) > 1 for r in events),
        sum(_role_state(r.selected_labels) == "OPPOSING" for r in events),
        len(components), max((len(c.event_ids) for c in components), default=0))


def _reconcile_period(members: tuple[SimOverlapMember, ...],
                      support: tuple[SimComparisonCohortSupport, ...], holdout: bool) -> None:
    labels = _label_inventory(support)
    if not {m.label for m in members} <= set(labels):
        raise ValueError("P754_UNKNOWN_LABEL")
    for row in support:
        label = SimOverlapLabel(row.label, row.role)
        selected = tuple(m for m in members if m.label == label)
        matched = sum(m.complete for m in selected)
        actual = (len(selected), matched, len(selected)-matched)
        expected = row.holdout_counts if holdout else row.development_counts
        if actual != (expected if expected is not None else (0, 0, 0)):
            raise ValueError("P754_COHORT_COUNT_DRIFT")


@dataclass(frozen=True, slots=True)
class SimPeriodOverlap:
    members: tuple[SimOverlapMember, ...]
    opportunities: tuple[SimUniqueOpportunity, ...]
    pairs: tuple[SimPairOverlap, ...]
    collisions: tuple[SimRoleCollision, ...]
    components: tuple[SimOverlapComponent, ...]
    concentration: SimOpportunityConcentration


def _period_overlap(report: SimValidationReport, support: tuple[SimComparisonCohortSupport, ...],
                    horizon: int, holdout: bool) -> SimPeriodOverlap:
    members = _members(report.events, report.cohorts)
    _reconcile_period(members, support, holdout)
    events = _opportunities(members)
    components = _components(events, horizon)
    return SimPeriodOverlap(members, events, _pair_overlap(_label_inventory(support), members),
                            _role_collisions(events), components, _concentration(events, components))


@dataclass(frozen=True, slots=True)
class SimCrossLabelOverlapReport:
    comparison_sha256: str
    longest_horizon: int
    development: SimPeriodOverlap
    holdout: SimPeriodOverlap
    receipt_sha256: str
    interpretation: str = "DESCRIPTIVE_SIM_OVERLAP_NOT_PORTFOLIO_OR_EFFECTIVE_SAMPLE_SIZE"
    action: str = "NO_SIGNAL"
    parameter_selection_authorized: bool = False
    market_oos_verified: bool = False
    release_ready: bool = False


def _overlap_verified(comparison: SimHoldoutComparison, evidence: SimHoldoutEvidence,
                      longest_horizon: int) -> SimCrossLabelOverlapReport:
    left = _period_overlap(evidence.development_report, comparison.joint_support,
                           longest_horizon, False)
    right = _period_overlap(evidence.holdout_report, comparison.joint_support,
                            longest_horizon, True)
    if {r.event_id for r in left.opportunities} & {r.event_id for r in right.opportunities}:
        raise ValueError("P755_PERIOD_COLLISION")
    payload = (comparison.receipt_sha256, longest_horizon, left, right)
    return SimCrossLabelOverlapReport(*payload, _fingerprint(("MFX:SIM:CROSS:LABEL:V1", payload)))


def compute_cross_label_overlap(comparison: SimHoldoutComparison, evidence: SimHoldoutEvidence,
                                freeze: SimHoldoutFreeze, window: SimHoldoutWindow,
                                report: SimValidationReport, study: SimWalkForwardStudy,
                                receipt: object, archive: SimM5Source, template: SimRollingRecipeTemplate,
                                plan: SimRollingWindowPlan, inputs: tuple[SimRollingEventInputs, ...],
                                evaluation_asof: datetime, design: SimWalkForwardPlan,
                                later: SimM5Source, holdout_inputs: tuple[SimRollingEventInputs, ...]
                                ) -> SimCrossLabelOverlapReport:
    verified = verify_holdout_comparison(comparison, evidence, freeze, window, report, study,
                                         receipt, archive, template, plan, inputs, evaluation_asof,
                                         design, later, holdout_inputs)
    return _overlap_verified(verified, evidence, design.profile.horizons[-1].m5_count)


def verify_cross_label_overlap(candidate: SimCrossLabelOverlapReport, comparison: SimHoldoutComparison,
                               evidence: SimHoldoutEvidence, freeze: SimHoldoutFreeze,
                               window: SimHoldoutWindow, report: SimValidationReport,
                               study: SimWalkForwardStudy, receipt: object, archive: SimM5Source,
                               template: SimRollingRecipeTemplate, plan: SimRollingWindowPlan,
                               inputs: tuple[SimRollingEventInputs, ...], evaluation_asof: datetime,
                               design: SimWalkForwardPlan, later: SimM5Source,
                               holdout_inputs: tuple[SimRollingEventInputs, ...]) -> SimCrossLabelOverlapReport:
    expected = compute_cross_label_overlap(comparison, evidence, freeze, window, report, study,
                                           receipt, archive, template, plan, inputs, evaluation_asof,
                                           design, later, holdout_inputs)
    if not _same_typed_receipt(candidate, expected):
        raise ValueError("P756_EXACT_OVERLAP_MISMATCH")
    return expected
