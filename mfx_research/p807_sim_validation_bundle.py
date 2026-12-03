"""Single-rebuild SIM validation comparison with reconciled report views."""
from __future__ import annotations

from mfx_research.p787_sim_validation_key_transition import _verified_run
from mfx_research.p767_sim_validation_artifact import _manifest


def _verified_pair(mode, previous: bytes, current: bytes,
                   previous_args: tuple, current_args: tuple) -> tuple:
    """One independently verified integrated report for each side."""
    left = _verified_run(mode, previous, previous_args)
    right = _verified_run(mode, current, current_args)
    return left, right, _manifest(left), _manifest(right)

 
from mfx_research.p777_sim_validation_transition import _compare_verified_artifacts


def _aggregate_view(left: dict, right: dict, same: bool) -> dict:
    return _compare_verified_artifacts(left, right, same)


from mfx_research.p787_sim_validation_key_transition import _compare_verified_keys


def _key_view(left, right, previous_args: tuple, current_args: tuple) -> dict:
    return _compare_verified_keys(left, right, previous_args, current_args)


from mfx_research.p797_sim_validation_cohort_transition import _compare_verified_cohorts


def _cohort_view(left, right, previous_args: tuple, current_args: tuple) -> dict:
    return _compare_verified_cohorts(left, right, previous_args, current_args)
