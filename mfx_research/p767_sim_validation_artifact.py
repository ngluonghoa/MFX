"""Read-only Validation-mode exchange of verified synthetic evidence, never a signal."""
from __future__ import annotations

from mfx_research.unified_modes import MfxMode, require_candidate_mode


def require_validation_artifact_mode(mode: MfxMode) -> None:
    """Research may compute candidates; only Validation may export this contract."""
    require_candidate_mode(mode)
    if mode is not MfxMode.VALIDATION:
        raise ValueError("P767_VALIDATION_MODE_REQUIRED")
