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
