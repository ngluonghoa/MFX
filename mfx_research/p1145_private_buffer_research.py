"""P1145: private Option B buffered closed-boundary research.

The candidate buffers are explicit MFX research comparisons on existing
SHA-audited EUR/USD MID boundary receipts, not original numerical approval
or the SIM-only P249 scenario. No policy is selected, no market fills.
"""
from collections import Counter
from decimal import Decimal

from mfx_research.p230_private_boundary_path import (
    PrivateBoundaryPath, PrivateBoundaryReceipt, PrivateSetupBoundary,
)
from mfx_research.unified_modes import MfxMode, require_candidate_mode

# Quote-price units for EUR/USD only; fixed before inspecting outcomes.
# 0, 0.5 and 1 pip are research comparisons, not a chosen buffer.
BUFFERS = (Decimal("0"), Decimal("0.00005"), Decimal("0.0001"))
_STATES = ("INVALIDATED", "INTACT_OBSERVED_GRID", "UNKNOWN")


def _path_disposition(path, buffer):
    if path is None:
        return None
    if (type(path) is not PrivateBoundaryPath
            or type(path.observed_closed_bars) is not int or path.observed_closed_bars < 0
            or type(path.closed_grid_complete) is not bool
            or type(path.unbuffered_boundary_breach) is not bool):
        raise ValueError("P1145_EXACT_PRIVATE_BOUNDARY_PATH_REQUIRED")
    minimum = path.minimum_signed_distance
    if ((minimum is None) != (path.observed_closed_bars == 0)
            or (minimum is not None
                and (type(minimum) is not Decimal or not minimum.is_finite()))
            or path.unbuffered_boundary_breach != (minimum is not None and minimum < 0)):
        raise ValueError("P1145_BOUNDARY_DISTANCE_DRIFT")
    if minimum is not None and minimum < -buffer:
        return True
    return False if path.closed_grid_complete else None


def evaluate_private_buffered_invalidation(boundary, *, buffer, mode=MfxMode.RESEARCH):
    """Private paired boolean/unknown input to the shared decision core.

    H1 and H4 are both selected for this research comparison. A witnessed
    strict breach is sufficient; absence of breach is not evidence of an
    intact setup unless both observed closed grids are complete.
    """
    require_candidate_mode(mode)
    if type(buffer) is not Decimal or not buffer.is_finite() or buffer < 0:
        raise ValueError("P1145_EXPLICIT_NONNEGATIVE_BUFFER_REQUIRED")
    if (type(boundary) is not PrivateBoundaryReceipt
            or type(boundary.sides) is not tuple
            or any(type(s) is not PrivateSetupBoundary for s in boundary.sides)
            or tuple(s.rule_id for s in boundary.sides) != ("B2", "S2")
            or boundary.buffer_selected or boundary.invalidation_rule_approved
            or boundary.publisher_first_known_verified or boundary.may_publish_buy_sell
            or boundary.may_trade or boundary.action != "NO_SIGNAL"):
        raise ValueError("P1145_PRIVATE_BOUNDARY_AUTHORITY_DRIFT")
    result = []
    for side in boundary.sides:
        paths = tuple(_path_disposition(path, buffer) for path in (side.h1, side.h4))
        result.append((side.rule_id, True if True in paths else
                       False if paths == (False, False) else None))
    return tuple(result)


def summarize_private_buffer_research(boundaries, *, mode=MfxMode.RESEARCH):
    """Non-directional aggregate over unique original setup-clock receipts."""
    require_candidate_mode(mode)
    if (type(boundaries) is not tuple or len(boundaries) > 32
            or any(type(b) is not PrivateBoundaryReceipt for b in boundaries)
            or len({b.cutoff_utc for b in boundaries}) != len(boundaries)):
        raise ValueError("P1145_BOUNDED_DISTINCT_SETUP_CLOCKS_REQUIRED")
    profiles = {}
    prior = None
    for buffer in BUFFERS:
        counts = Counter()
        for boundary in boundaries:
            for _, state in evaluate_private_buffered_invalidation(
                    boundary, buffer=buffer, mode=mode):
                counts["INVALIDATED" if state is True else
                       "INTACT_OBSERVED_GRID" if state is False else "UNKNOWN"] += 1
        if sum(counts.values()) != 2 * len(boundaries):
            raise ValueError("P1145_RESEARCH_DENOMINATOR")
        if prior is not None and counts["INVALIDATED"] > prior["INVALIDATED"]:
            raise ValueError("P1145_BUFFER_MONOTONICITY")
        profiles[str(buffer)] = {s: counts[s] for s in _STATES}
        prior = counts
    return {"schema": "MFX_P1145_PRIVATE_BUFFER_RESEARCH_V1",
            "setups": len(boundaries), "side_observations_per_profile": 2 * len(boundaries),
            "frames": ["H1", "H4"], "buffer_unit": "EUR_USD_QUOTE_PRICE",
            "profiles": profiles, "parameter_selected": False,
            "independent_samples_inferred": False,
            "original_numeric_approved": False, "publisher_first_known_verified": False,
            "historical_oos_qualified": False, "may_publish_buy_sell": False,
            "may_trade": False, "action": "NO_SIGNAL"}
