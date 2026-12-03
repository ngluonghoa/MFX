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
