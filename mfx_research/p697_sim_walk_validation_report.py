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
