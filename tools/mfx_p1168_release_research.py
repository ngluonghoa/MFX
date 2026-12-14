"""Release-first private observed MID research. No signal or execution authority."""
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal

from mfx_research.unified_modes import MfxMode, require_candidate_mode
from tools.mfx_p1167_full_delayed_replay import full_delayed_rows


def private_dataset(raw, commits, native, history, *, mode=MfxMode.RESEARCH):
    """Return internally bound source receipts; never serialize raw data."""
    require_candidate_mode(mode)
    joint, rows = full_delayed_rows(raw, commits, native, history)
    selected = joint[-len(rows):] if rows else ()
    if len(selected) != len(rows):
        raise ValueError("P1168_DATASET_DENOMINATOR")
    for i, row in zip(selected, rows):
        known, end = commits[i]
        if row.archive_decision_utc != known or row.trigger_end_utc != end-timedelta(minutes=15):
            raise ValueError("P1168_ORIGINAL_CLOCK_DRIFT")
    return len(joint), tuple(zip(selected, rows))


@dataclass(frozen=True, slots=True)
class ResearchProfile:
    width: int
    buffer: Decimal

    def __post_init__(self):
        if (type(self.width) is not int or self.width not in (1, 2)
                or type(self.buffer) is not Decimal or self.buffer not in
                (Decimal("0"), Decimal("0.00005"), Decimal("0.0001"))):
            raise ValueError("P1169_FIXED_RESEARCH_PROFILE")

    @property
    def key(self):
        return f"{self.width}:{self.buffer}"


# Reuse the already investigated width and buffer grids. Fixed before any
# outcome inspection; this is a research hypothesis, not a production policy.
PROFILES = tuple(ResearchProfile(w, b) for w in (1, 2)
                 for b in (Decimal("0"), Decimal("0.00005"), Decimal("0.0001")))
HORIZON = 12  # one hour of whole, subsequent M5 bars
ROUND_TRIP_COSTS = (Decimal("0"), Decimal("0.0001"))
TARGET_R = Decimal("2")
MIN_CALIBRATION_EVENTS = 20  # conservative provisional research screen
