"""Key-local diagnostic changes between separately verified synthetic runs."""
from __future__ import annotations

from mfx_research.p757_sim_integrated_validation import compute_integrated_validation
from mfx_research.p767_sim_validation_artifact import (
    _decode_artifact, _encode_artifact, _manifest, require_validation_artifact_mode,
)


def _verified_run(mode, candidate: bytes, args: tuple):
    """Rebuild once and bind the full report to its exact aggregate artifact."""
    require_validation_artifact_mode(mode)
    _decode_artifact(candidate)
    if type(args) is not tuple or len(args) != 14:
        raise ValueError("P787_EXACT_RUN_ARGUMENTS")
    report = compute_integrated_validation(*args)
    if candidate != _encode_artifact(_manifest(report)):
        raise ValueError("P787_EXACT_ARTIFACT_BINDING")
    return report
