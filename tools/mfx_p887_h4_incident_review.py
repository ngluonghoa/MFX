"""P887: read-only exact second H4 incident candidate; no recovery authority.

No Drive adapter, entrypoint, provider call or writes. P330 remains unchanged.
"""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

from mfx_cache.native_htf_archive import NativeSealedPlan, plan_native_sealed
from tools.mfx_native_htf_drive_seal import (
    NativeArchiveState, _batch_from_chunk, audit_native_archive,
)
from tools.run_mfx_native_htf_cache_audit import h4_orphan_review_fingerprint

SYMBOL = "EUR/USD"
INTERVAL = "4h"
INCIDENT_FINGERPRINT = (
    "7f271b68abb44e1a38340509e8c4f970575411a8bee7edbdf6566c37f8b3e583"
)


def _audit(store: Any) -> NativeArchiveState:
    return audit_native_archive(store, symbol=SYMBOL, interval=INTERVAL)


def _candidate(
    store: Any, state: NativeArchiveState, *, now_utc: datetime,
) -> NativeSealedPlan:
    if (type(now_utc) is not datetime or now_utc.tzinfo is None
            or now_utc.utcoffset() != timedelta(0)):
        raise ValueError("P887_UTC_REQUIRED")
    if ((state.manifest_count, state.chunk_count) != (94, 95)
            or len(state.uncommitted_chunk_names) != 1):
        raise ValueError("P887_INCIDENT_STATE_CHANGED")
    observed = h4_orphan_review_fingerprint(store, state, now_utc=now_utc)
    if observed is None or observed != INCIDENT_FINGERPRINT:
        raise ValueError("P887_INCIDENT_FINGERPRINT_MISMATCH")
    raw = store.read("chunk", state.uncommitted_chunk_names[0])
    plan = plan_native_sealed(_batch_from_chunk(raw), previous=state.last_manifest)
    if (plan is None or plan.chunk != raw
            or plan.chunk_name != state.uncommitted_chunk_names[0]):
        raise ValueError("P887_ORPHAN_CHANGED")
    if (h4_orphan_review_fingerprint(store, state, now_utc=now_utc)
            != INCIDENT_FINGERPRINT):
        raise ValueError("P887_INCIDENT_FINGERPRINT_MISMATCH")
    # Bind the exact returned plan as well, not only the independently
    # re-read diagnostic: the orphan may change between the two reads.
    from mfx_cache.td_m5_codec import digest
    if digest({
        "schema": "MFX_H4_ORPHAN_REVIEW_V1",
        "symbol": SYMBOL, "interval": INTERVAL,
        "manifest_count": state.manifest_count, "chunk_count": state.chunk_count,
        "parent_sha256": digest(state.last_manifest),
        "chunk_sha256": digest(plan.chunk),
        "candidate_manifest_sha256": digest(plan.manifest),
    }) != INCIDENT_FINGERPRINT:
        raise ValueError("P887_CANDIDATE_FINGERPRINT_MISMATCH")
    return plan


def review_incident(store: Any, *, now_utc: datetime) -> dict[str, Any]:
    """Return a redacted exact incident review, never authorization."""
    before = _audit(store)
    _candidate(store, before, now_utc=now_utc)
    current = _audit(store)
    if current != before:
        raise ValueError("P887_ARCHIVE_CHANGED")
    _candidate(store, current, now_utc=now_utc)
    return {
        "status": "EXACT_H4_INCIDENT_REVIEW",
        "fingerprint_sha256": INCIDENT_FINGERPRINT,
        "manifest_count": 94, "chunk_count": 95,
        "uncommitted_chunks": 1, "candidate_publication_eligible": True,
        "recovery_authorized": False, "source_admitted": False,
        "drive_writes": 0, "provider_price_requests": 0, "broker_orders": 0,
    }
