"""P1161 distinguish absent anchors, incomplete grids and empty closed grids."""
from collections import Counter

from mfx_research.p230_private_boundary_path import (
    BUFFERS, _path_disposition, summarize_private_buffer_research,
)
from mfx_research.unified_modes import MfxMode

_STATES = ("NO_ANCHOR", "INCOMPLETE_NO_BREACH", "EMPTY_COMPLETE",
           "OBSERVED_COMPLETE", "BREACH_COMPLETE", "BREACH_INCOMPLETE")


def _custody(path, buffer):
    if path is None:
        return "NO_ANCHOR"
    value = _path_disposition(path, buffer)
    if value is True:
        return "BREACH_COMPLETE" if path.closed_grid_complete else "BREACH_INCOMPLETE"
    if value is None:
        return "INCOMPLETE_NO_BREACH"
    return "OBSERVED_COMPLETE" if path.observed_closed_bars else "EMPTY_COMPLETE"


def boundary_grid_custody(boundaries, *, mode=MfxMode.RESEARCH):
    summarize_private_buffer_research(boundaries, mode=mode)
    profiles = {}
    for buffer in BUFFERS:
        frames = {}
        for frame in ("h1", "h4"):
            counts = Counter(_custody(getattr(side, frame), buffer)
                             for row in boundaries for side in row.sides)
            if sum(counts.values()) != 2 * len(boundaries):
                raise ValueError("P1145_RESEARCH_DENOMINATOR")
            frames[frame] = {s: counts[s] for s in _STATES}
        profiles[str(buffer)] = frames
    return {"schema": "MFX_P1161_BOUNDARY_GRID_CUSTODY_V1",
            "setups": len(boundaries), "profiles": profiles,
            "empty_grid_implies_price_observation": False,
            "parameter_selected": False, "historical_oos_qualified": False,
            "may_trade": False, "may_publish_buy_sell": False, "action": "NO_SIGNAL"}
