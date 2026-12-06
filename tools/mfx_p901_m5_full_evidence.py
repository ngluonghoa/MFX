"""Independent full raw M5 source evidence; no market or release authority."""
from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from mfx_cache.td_m5_codec import digest, ClosedM5Bar
from mfx_cache.v2_batch_commit import _name, _validate_manifest
from tools.mfx_m5_rolling_manifest_audit import (
    ROOT_UTC, ROOT_MANIFEST_SHA256, MAX_ROOTED_MANIFESTS,
)
from tools.mfx_m5_full_sha_two_anchor_audit import (
    REVIEWED_CHECKPOINT_UTC, REVIEWED_CHECKPOINT_SHA256, REVIEWED_CHECKPOINT_PAIRS,
)
from tools.run_mfx_m5_h4_live_parity_audit import _m5_archive

# 602nd pair observed by independent native P50 tail audit 47607250144,
# job145948577991, 2026-12-06. A rollback floor, NOT old raw SHA proof.
OBSERVED_PINS = (
    (1, ROOT_UTC, ROOT_MANIFEST_SHA256),
    (REVIEWED_CHECKPOINT_PAIRS, REVIEWED_CHECKPOINT_UTC, REVIEWED_CHECKPOINT_SHA256),
    (602, "2026-12-05T22:00:00+00:00",
     "6eab88db73936d46ec686ffd5dfddeba7bdff7eaed623b6450f035bbdd8d0c1f"),
)


def full_pinned_archive(store: Any, *, now: datetime,
                        pins=OBSERVED_PINS) -> tuple[tuple[ClosedM5Bar, ...], dict[str, Any]]:
    """Fixture pins exist only for offline tests; hosted entrypoint fixes defaults."""
    names = store.list_names("manifest")
    chunks = store.list_names("chunk")
    if (type(names) is not tuple or type(chunks) is not tuple
            or names != tuple(sorted(set(names)))
            or chunks != tuple(sorted(set(chunks)))
            or not 1 <= len(names) == len(chunks) <= MAX_ROOTED_MANIFESTS):
        raise ValueError("P901_EXACT_BOUNDED_ARCHIVE_REQUIRED")
    if (type(pins) is not tuple or len(pins) != 3
            or pins[0][0] != 1
            or not all(type(i) is int and 1 <= i <= len(names)
                       and type(sha) is str and len(sha) == 64
                       and all(c in "0123456789abcdef" for c in sha)
                       for i, _, sha in pins)
            or not pins[0][0] < pins[1][0] < pins[2][0]):
        raise ValueError("P901_THREE_EXACT_PINS_REQUIRED")
    for i, label, sha in pins:
        name = names[i-1]
        if name != _name("manifest", label, sha):
            raise ValueError("P901_PIN_OR_ROLLBACK_DRIFT")
        body = store.read("manifest", name)
        if (_validate_manifest(name, body) != label or digest(body) != sha
                or body["total_batches"] != i):
            raise ValueError("P901_PIN_CONTENT_DRIFT")
    raw, receipt = _m5_archive(store, now_utc=now, max_hours=MAX_ROOTED_MANIFESTS)
    if (len(raw) != 12*len(names)
            or receipt["m5_manifest_chunk_pairs_full_sha_verified"] != len(names)
            or not receipt["m5_full_bounded_chain_verified"]
            or store.list_names("manifest") != names
            or store.list_names("chunk") != chunks):
        raise ValueError("P901_FULL_ARCHIVE_RECONCILIATION_FAILED")
    for i, _, sha in pins:
        if digest(store.read("manifest", names[i-1])) != sha:
            raise ValueError("P901_PIN_CHANGED_DURING_SCAN")
    if digest(store.read("manifest", names[-1])) != receipt["m5_latest_manifest_sha256"]:
        raise ValueError("P901_TIP_CHANGED_DURING_SCAN")
    return raw, receipt
