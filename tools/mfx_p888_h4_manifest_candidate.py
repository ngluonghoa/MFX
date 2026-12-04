"""P888: isolated manifest-only recovery candidate for the second H4 orphan.

No runtime entrypoint, real Drive adapter or workflow dispatch is supplied.
The caller would need separately owner-authorized operational execution
under the existing cooperative cache lock. The token is not authorization.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any

from mfx_cache.td_m5_codec import digest
from tools import mfx_p887_h4_incident_review as review

CONFIRMATION = "RECOVER_H4_94_95_EXACT_INCIDENT"


def recover_exact_incident(
    store: Any, *, now_utc: datetime, confirmation: str,
    approved_fingerprint: str,
) -> dict[str, Any]:
    """Candidate for separately authorized use; fail closed, never retry."""
    if (type(confirmation) is not str or confirmation != CONFIRMATION
            or type(approved_fingerprint) is not str
            or approved_fingerprint != review.INCIDENT_FINGERPRINT):
        raise ValueError("P888_EXACT_INCIDENT_CONFIRMATION_REQUIRED")
    before = review._audit(store)
    plan = review._candidate(store, before, now_utc=now_utc)
    current = review._audit(store)
    if current != before:
        raise ValueError("P888_ARCHIVE_CHANGED_BEFORE_WRITE")
    checked = review._candidate(store, current, now_utc=now_utc)
    if checked != plan:
        raise ValueError("P888_CANDIDATE_CHANGED_BEFORE_WRITE")
    parent = current.latest_manifest_name
    if (parent is None
            or store.read("manifest", parent) != current.last_manifest
            or store.read("chunk", plan.chunk_name) != plan.chunk
            or plan.manifest_name in store.list_names("manifest")):
        raise ValueError("P888_PARENT_OR_DESTINATION_CHANGED")
    # This is the only possible mutation. No retries or compensating
    # destructive action, including when an ambiguous write raises.
    store.put_if_absent("manifest", plan.manifest_name, plan.manifest)
    readback = store.read("manifest", plan.manifest_name)
    if readback != plan.manifest or digest(readback) != plan.manifest_sha256:
        raise ValueError("P888_MANIFEST_READBACK_MISMATCH")
    after = review._audit(store)
    if ((after.manifest_count, after.chunk_count) != (95, 95)
            or after.uncommitted_chunk_names
            or after.latest_manifest_name != plan.manifest_name
            or after.last_manifest != plan.manifest
            or digest(after.last_manifest) != plan.manifest_sha256):
        raise ValueError("P888_POST_AUDIT_MISMATCH_NO_RETRY")
    return {
        "status": "H4_EXACT_MANIFEST_RECOVERY_CANDIDATE_COMPLETE",
        "fingerprint_sha256": approved_fingerprint,
        "manifest_count_before": 94, "chunk_count_before": 95,
        "manifest_count_after": 95, "chunk_count_after": 95,
        "uncommitted_chunks_after": 0, "manifest_creates_max": 1,
        "chunk_writes": 0, "overwrites": 0, "deletes": 0,
        "provider_price_requests": 0, "broker_orders": 0,
        "source_admitted": False, "independent_audit_required": True,
    }
