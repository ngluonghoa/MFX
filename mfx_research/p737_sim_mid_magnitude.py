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
