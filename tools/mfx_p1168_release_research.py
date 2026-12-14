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
