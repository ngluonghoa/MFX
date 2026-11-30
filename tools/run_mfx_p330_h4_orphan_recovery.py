"""P330: owner-approved one incident, manifest-only H4 recovery.

No provider call, new chunk, deletion, overwrite, D1/M5 access or signals.
The caller must hold the existing cooperative cache workflow lock.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import json
import os
from typing import Any

from mfx_cache.native_htf_archive import (
    NativeSealedPlan, plan_native_sealed, verify_native_sealed,
)
from mfx_cache.native_htf_incremental import SOURCE_PUBLICATION_BUFFER
from mfx_cache.td_m5_codec import digest
from tools.mfx_native_htf_drive_seal import (
    NativeArchiveState, PrivateNativeDriveStore, _batch_from_chunk,
    audit_native_archive, native_append_slots_remaining,
)
from tools.run_a04_p45_cloud_twelve_data_cache import (
    _drive_auth_info, _require_oauth_cache_folders, _session,
)

SYMBOL = "EUR/USD"
INTERVAL = "4h"
UTC = timezone.utc
CONFIRMATION = "RECOVER_H4_93_94"


def _audit(store: Any) -> NativeArchiveState:
    return audit_native_archive(store, symbol=SYMBOL, interval=INTERVAL)


def _plan(store: Any, state: NativeArchiveState,
          now_utc: datetime) -> NativeSealedPlan:
    if (type(state) is not NativeArchiveState
            or type(state.manifest_count) is not int
            or type(state.chunk_count) is not int
            or (state.manifest_count, state.chunk_count) != (93, 94)
            or type(state.last_manifest) is not dict
            or type(state.uncommitted_chunk_names) is not tuple
            or len(state.uncommitted_chunk_names) != 1
            or native_append_slots_remaining(
                state, reuse_existing_orphan=True) < 1):
        raise ValueError("P330_INCIDENT_STATE_CHANGED")
    name = state.uncommitted_chunk_names[0]
    raw = store.read("chunk", name)
    batch = _batch_from_chunk(raw)
    plan = plan_native_sealed(batch, previous=state.last_manifest)
    if (plan is None or plan.symbol != SYMBOL or plan.interval != INTERVAL
            or plan.chunk_name != name or digest(raw) != plan.chunk_sha256
            or raw != plan.chunk or digest(plan.chunk) != plan.chunk_sha256):
        raise ValueError("P330_ORPHAN_NOT_EXACT")
    verify_native_sealed(plan, previous=state.last_manifest)
    for bar in batch.closed_bars:
        opened = datetime.strptime(
            bar.native_open_label, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
        if opened + timedelta(hours=4) + SOURCE_PUBLICATION_BUFFER > now_utc:
            raise ValueError("P330_H4_NOT_PUBLICATION_ELIGIBLE")
    return plan


def recover_h4_orphan(store: Any, *, now_utc: datetime) -> dict[str, Any]:
    """Create at most the exact missing manifest; fail closed on drift."""
    if (type(now_utc) is not datetime or now_utc.tzinfo is None
            or now_utc.utcoffset() != timedelta(0)):
        raise ValueError("P330_UTC_REQUIRED")
    before = _audit(store)
    plan = _plan(store, before, now_utc)
    current = _audit(store)
    if current != before or digest(asdict(current)) != digest(asdict(before)):
        raise ValueError("P330_PARENT_OR_NAMESPACE_CHANGED")
    if (digest(store.read("chunk", plan.chunk_name)) != plan.chunk_sha256
            or plan.manifest_name in store.list_names("manifest")):
        raise ValueError("P330_ORPHAN_OR_MANIFEST_CHANGED")
    # One possible destination mutation, with exact immutable readback.
    store.put_if_absent("manifest", plan.manifest_name, plan.manifest)
    if digest(store.read("manifest", plan.manifest_name)) != plan.manifest_sha256:
        raise ValueError("P330_MANIFEST_READBACK_MISMATCH")
    after = _audit(store)
    if (after.manifest_count != 94 or after.chunk_count != 94
            or after.uncommitted_chunk_names
            or after.latest_manifest_name != plan.manifest_name
            or after.last_manifest != plan.manifest
            or digest(after.last_manifest) != plan.manifest_sha256):
        raise ValueError("P330_POST_AUDIT_MISMATCH_NO_RETRY")
    return {
        "status": "H4_ORPHAN_MANIFEST_RECOVERED",
        "interval": INTERVAL,
        "manifest_count_before": 93, "chunk_count_before": 94,
        "manifest_count_after": 94, "chunk_count_after": 94,
        "uncommitted_chunks_after": 0, "manifest_creates_max": 1,
        "chunk_writes": 0, "deletes": 0, "overwrites": 0,
        "provider_price_requests": 0, "broker_orders": 0,
        "source_admitted": False, "independent_audit_required": True,
    }


def main() -> None:
    gates = ("MFX_REAL_CACHE_ENABLED", "MFX_V2_BATCH_CACHE_ACCEPTED",
             "MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED")
    if (any(os.environ.get(k) != "true" for k in gates)
            or os.environ.get("GITHUB_REPOSITORY") != "ngluonghoa/MFX"
            or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
            or os.environ.get("GITHUB_REF") != "refs/heads/main"
            or os.environ.get("MFX_P330_RECOVERY_CONFIRMATION") != CONFIRMATION):
        raise ValueError("P330_MANUAL_AUTHORIZATION_REQUIRED")
    auth = _drive_auth_info()
    _require_oauth_cache_folders(auth)
    store = PrivateNativeDriveStore(
        _session(auth), symbol=SYMBOL, interval=INTERVAL)
    result = recover_h4_orphan(store, now_utc=datetime.now(UTC))
    print("MFX_P330_H4_RECOVERY " + json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
