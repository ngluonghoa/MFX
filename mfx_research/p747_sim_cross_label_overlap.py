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
