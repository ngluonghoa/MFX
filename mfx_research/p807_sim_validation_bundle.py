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
