"""Read-only comparison of independently rebuilt SIM validation runs."""
from __future__ import annotations

from mfx_research.p767_sim_validation_artifact import (
    _decode_artifact, verify_validation_artifact,
)
from mfx_research.unified_modes import MfxMode


def _verified_pair(mode: MfxMode, previous: bytes, current: bytes,
                   previous_args: tuple, current_args: tuple) -> tuple[dict, dict]:
    """Both inputs must independently match their original evidence."""
    if type(previous_args) is not tuple or type(current_args) is not tuple:
        raise ValueError("P777_EXACT_EVIDENCE_ARGUMENTS")
    left = verify_validation_artifact(previous, mode, *previous_args)
    right = verify_validation_artifact(current, mode, *current_args)
    return _decode_artifact(left), _decode_artifact(right)
