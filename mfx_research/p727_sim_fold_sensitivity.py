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
