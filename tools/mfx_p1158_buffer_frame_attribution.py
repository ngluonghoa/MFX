"""P1158 exact frame-level source of invalidation or incomplete evidence."""
from collections import Counter

from mfx_research.p230_private_boundary_path import (
    BUFFERS, _path_disposition, summarize_private_buffer_research,
)
from mfx_research.unified_modes import MfxMode

_STATES = ("BOTH_BREACH", "H1_ONLY_BREACH", "H4_ONLY_BREACH", "BOTH_INTACT",
           "H1_UNKNOWN", "H4_UNKNOWN", "BOTH_UNKNOWN")


def _classify(h1, h4):
    if h1 is True:
        return "BOTH_BREACH" if h4 is True else "H1_ONLY_BREACH"
    if h4 is True:
        return "H4_ONLY_BREACH"
    if h1 is None:
        return "BOTH_UNKNOWN" if h4 is None else "H1_UNKNOWN"
    return "H4_UNKNOWN" if h4 is None else "BOTH_INTACT"


def frame_attribution(boundaries, *, mode=MfxMode.RESEARCH):
    baseline = summarize_private_buffer_research(boundaries, mode=mode)
    profiles = {}
    for b in BUFFERS:
        counts = Counter(_classify(_path_disposition(side.h1, b),
                                   _path_disposition(side.h4, b))
                         for r in boundaries for side in r.sides)
        expected = baseline["profiles"][str(b)]
        if (sum(counts[s] for s in _STATES[:3]) != expected["INVALIDATED"]
                or counts["BOTH_INTACT"] != expected["INTACT_OBSERVED_GRID"]
                or sum(counts[s] for s in _STATES[4:]) != expected["UNKNOWN"]):
            raise ValueError("P1145_RESEARCH_DENOMINATOR")
        profiles[str(b)] = {s: counts[s] for s in _STATES}
    return {"schema": "MFX_P1158_FRAME_ATTRIBUTION_V1", "setups": len(boundaries),
            "profiles": profiles, "parameter_selected": False,
            "historical_oos_qualified": False, "may_trade": False,
            "may_publish_buy_sell": False, "action": "NO_SIGNAL"}
