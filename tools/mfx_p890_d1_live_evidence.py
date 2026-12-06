"""Live private D1 source-evidence diagnostics; never select canonical prices."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any, Callable

from mfx_research.p219_m5_archive_time_prefixes import _metadata_index
from mfx_research.p254_d1_research_vintage import select_private_d1_research_vintage
from tools.audit_mfx_p209_d1_private_cache import PrivateSnapshot, audit_snapshot_records

History = tuple[tuple[datetime, PrivateSnapshot], ...]


def read_history(store: Any, *, original: Any, now: datetime,
                 metadata: Callable[[], tuple[Any, ...]]) -> History:
    """Bind independently SHA-verified records to stable current Drive clocks."""
    before = metadata()
    records = audit_snapshot_records(store, original=original, now_utc=now)
    index = _metadata_index(tuple(item[1] for item in before),
                            tuple(name for name, _ in records), now)
    history = tuple((index[name].created_utc, snap) for name, snap in records)
    select_private_d1_research_vintage(history, cutoff=now)
    if metadata() != before:
        raise ValueError("P890_METADATA_DRIFT")
    return history
