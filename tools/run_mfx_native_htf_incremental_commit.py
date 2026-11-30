"""A04/P0.59/P0.64 — gated hourly + manual native EUR/USD H4/D1 writer.

P0.64 schedules the previously manual-tested P0.59 source-native incremental
commit every UTC hour at :25, without changing its data integrity or quota
contracts. Both modes preflight both archives BEFORE provider calls; skip
intervals without newly eligible closed slots. No broker or BUY/SELL.
"""
from __future__ import annotations

from dataclasses import asdict
from datetime import timedelta, date
from zoneinfo import ZoneInfo
from datetime import datetime, timezone
import json
import os
from typing import Any

from mfx_cache.native_fx_htf import parse_native_forex
from mfx_cache.td_m5_codec import digest
from mfx_cache.p180_d1_overlap_diagnosis import diagnose_p171_overlap_source
from mfx_cache.p200_p192_d1_sha_diff_forensics import (
    diagnose_p192_owner_overlap,
)
from mfx_cache.p204_p192_d1_revision_review import (
    build_p192_revision_review, public_p192_revision_review,
)
from mfx_cache.p207_p192_d1_disjoint_research_fork import (
    build_p192_disjoint_research_fork,
)
from mfx_cache.p208_p192_revision_vintage_dryrun import (
    prepare_disjoint_p192_revision_vintage,
)
from mfx_cache.p209_d1_revision_snapshot_cache import (
    PrivateP209D1Store, cache_revised_d1_snapshot,
)
from mfx_cache.p202_p192_h4_only_isolation import (
    VERSION as P202_VERSION, eligible_p192_h4_only,
)
from mfx_cache.p185_p171_d1_revision_review import (
    build_p171_revision_review, public_p171_revision_review,
)
from mfx_cache.p183_p171_changed_sha_h4_isolation import (
    VERSION as P183_VERSION, eligible_for_h4_only,
)
from mfx_cache.native_d1_fresh_epoch import (
    PrivateD1FreshEpochStore, audit_fresh_epoch,
    plan_fresh_epoch_fetch, plan_fresh_epoch_seal, commit_fresh_epoch,
)
from mfx_cache.native_d1_epoch_20261118 import (
    PrivateD1FreshEpochStore as PrivateD1Nov18Store,
    audit_fresh_epoch as audit_nov18_epoch,
    plan_fresh_epoch_fetch as plan_nov18_fetch,
    plan_fresh_epoch_seal as plan_nov18_seal,
    commit_fresh_epoch as commit_nov18_epoch,
)
from mfx_cache.native_htf_archive import MAX_BATCH_BARS, plan_native_sealed, verify_native_sealed
from mfx_cache.native_htf_revision_diagnostics import (
    QUARANTINE_CODES, summarize_native_revision_quarantine,
)
from mfx_cache.native_d1_quarantine_stage import (
    PrivateD1QuarantineStore, stage_d1_quarantine_snapshot,
)
from mfx_cache.native_htf_sha_forensics import (
    NativeAuditReadThroughWitness, classify_stored_vs_refetched_native,
)
from mfx_cache.native_htf_incremental import (
    NATIVE_INTERVALS, SYMBOL, IncrementalFetchPlan, plan_native_fetch,
    validate_incremental_source,
)
from tools.mfx_native_htf_drive_seal import (
    PrivateNativeDriveStore, audit_native_archive, commit_native_batch,
    native_append_slots_remaining, MAX_NATIVE_FILES,
)
from tools.run_a04_p45_cloud_twelve_data_cache import _settings, _session
from tools.run_a04_p46_cloud_batch_cache import quota_headroom
from tools.run_mfx_native_htf_probe import _usage, _read_payload, TIME_SERIES_URL


def _same_audited_state(observed: Any, expected: Any) -> bool:
    """Typed exact state comparison; Python bool/int equality is insufficient."""
    return (type(observed) is type(expected)
            and observed == expected
            and digest(asdict(observed)) == digest(asdict(expected)))


def summarize_incremental_receipts(
    receipts: list[dict[str,Any]],
) -> dict[str,Any]:
    """Separate actual immutable writes from vendor-side stale responses.

    A source request and a successful SHA audit do NOT establish that a
    new candle was persisted. Reject impossible storage receipts rather
    than reporting a misleading 'COMMITTED' status.
    """
    if type(receipts) is not list or not receipts:
        raise ValueError("P060_NATIVE_RECEIPTS_REQUIRED")
    accepted = {
        "NO_NEW_CLOSED_NATIVE_BAR",
        "NATIVE_BATCH_COMMITTED",
        "RECOVERED_ORPHAN_AND_COMMITTED",
    }
    seen: set[str] = set()
    committed: list[str] = []
    vendor_stale: list[str] = []
    new_total = 0
    for r in receipts:
        if (type(r) is not dict
                or r.get("status") not in accepted
                or r.get("symbol") != SYMBOL
                or r.get("interval") not in NATIVE_INTERVALS
                or r["interval"] in seen
                or type(r.get("newly_closed_native_bars")) is not int
                or not 0 <= r["newly_closed_native_bars"] <= MAX_BATCH_BARS
                or type(r.get("drive_objects_created_max")) is not int
                or not 0 <= r["drive_objects_created_max"] <= 2
                or type(r.get("broker_orders")) is not int
                or r["broker_orders"] != 0):
            raise ValueError("P060_NATIVE_INVALID_COMMIT_RECEIPT")
        seen.add(r["interval"])
        n = r["newly_closed_native_bars"]
        if r["status"] == "NO_NEW_CLOSED_NATIVE_BAR":
            if n != 0 or r["drive_objects_created_max"] != 0:
                raise ValueError("P060_NATIVE_STALE_RECEIPT_HAS_WRITES")
            vendor_stale.append(r["interval"])
        else:
            if n < 1 or r["drive_objects_created_max"] not in (1,2):
                raise ValueError("P060_NATIVE_COMMIT_RECEIPT_NO_NEW_BARS")
            expected_objects = 2 if r["status"] == "NATIVE_BATCH_COMMITTED" else 1
            if r["drive_objects_created_max"] != expected_objects:
                raise ValueError("P302_NATIVE_COMMIT_RECEIPT_STATUS_OBJECT_MISMATCH")
            committed.append(r["interval"])
        new_total += n
    return {
        "status": ("NATIVE_INCREMENTAL_NEW_BARS_COMMITTED" if new_total
                   else "NATIVE_INCREMENTAL_PROVIDER_STALE_NO_NEW_BAR"),
        "total_newly_closed_native_bars": new_total,
        "intervals_with_new_native_bars": committed,
        "intervals_provider_stale_no_new_bar": vendor_stale,
    }


# P0.168 is an explicit cross-TF *isolation* rule, NOT a D1 revision
# clearance. If the exact documented native D1 source discrepancy persists,
# a separately validated H4 may append while D1 remains unwritten/NO_SIGNAL.
# Unknown incidents, missing SHA custody, or unvalidated H4 always fail
# before any scoped append.
KNOWN_D1_INCIDENT_LABEL = "2026-11-11"


def _confirmed_known_d1_hold(diagnostic: Any) -> bool:
    """Requires already full-SHA-audited OLD D1 and exact refetched OHLC drift.

    SHA equality or a matching incident label alone NEVER authorizes a write.
    This only permits the other, independently full-validated H4 interval.
    """
    if type(diagnostic) is not dict:
        return False
    # JSON bool/float compare equal to integer counts in Python. The
    # exact incident exception requires genuine integer evidence.
    count_fields = (
        "numeric_ohlc_changed_count", "overlap_sha_changed_count",
        "overlap_sha_unchanged_count", "overlap_labels_missing_count",
        "previous_sha_index_count", "drive_writes",
        "additional_vendor_calls", "additional_drive_gets", "broker_orders",
    )
    if any(type(diagnostic.get(key)) is not int for key in count_fields):
        return False
    return (
        diagnostic.get("interval") == "1day"
        and diagnostic.get("first_changed_label") == KNOWN_D1_INCIDENT_LABEL
        and diagnostic.get("last_changed_label") == KNOWN_D1_INCIDENT_LABEL
        and diagnostic.get("quarantine_reason")
            == "P059_SOURCE_NATIVE_REVISION_QUARANTINE"
        and diagnostic.get("numeric_ohlc_changed_count") == 1
        and diagnostic.get("overlap_sha_changed_count") == 1
        and diagnostic.get("overlap_sha_unchanged_count") == 15
        and diagnostic.get("overlap_labels_missing_count") == 0
        and diagnostic.get("previous_sha_index_count") == 16
        and diagnostic.get("full_sha_audited_old_raw_overlap_compared") is True
        and diagnostic.get("stored_vs_refetched_numeric_ohlc_difference_observed")
            is True
        and diagnostic.get("source_vendor_revision_cause_independently_attributed")
            is False
        and diagnostic.get("source_mutation_or_quarantine_override_authorized")
            is False
        and diagnostic.get("drive_writes") == 0
        and diagnostic.get("additional_vendor_calls") == 0
        and diagnostic.get("additional_drive_gets") == 0
        and diagnostic.get("broker_orders") == 0
    )


def verify_legacy_quarantine_receipt(receipt: Any, *, closed_bars: int,
                                     observed_at_utc: Any) -> None:
    """No H4 append or public summary until the isolated receipt is exact."""
    from datetime import datetime as ReceiptDatetime
    keys = {"status", "observations_created", "closed_bars_custodied",
            "first_runner_observation_utc", "d1_canonical_writes",
            "may_publish_buy_sell"}
    if (type(receipt) is not dict or set(receipt) != keys
            or type(receipt.get("status")) is not str
            or any(type(receipt.get(key)) is not int for key in (
                "observations_created", "closed_bars_custodied",
                "d1_canonical_writes"))
            or receipt["d1_canonical_writes"] != 0
            or receipt["may_publish_buy_sell"] is not False
            or receipt["closed_bars_custodied"] != closed_bars):
        raise ValueError("P169_D1_QUARANTINE_AUTHORITY_DRIFT")
    status_counts = {
        "D1_QUARANTINE_NEW_SHA_SOURCE_SEALED": 1,
        "D1_QUARANTINE_IDENTICAL_SOURCE_ALREADY_SEALED": 0,
    }
    if status_counts.get(receipt["status"]) != receipt["observations_created"]:
        raise ValueError("P320_D1_QUARANTINE_RECEIPT_STATUS_COUNT")
    stamp = receipt["first_runner_observation_utc"]
    if type(stamp) is not str:
        raise ValueError("P320_D1_QUARANTINE_RECEIPT_CLOCK")
    try:
        first = ReceiptDatetime.fromisoformat(stamp)
    except ValueError as exc:
        raise ValueError("P320_D1_QUARANTINE_RECEIPT_CLOCK") from exc
    if (first.utcoffset() != timedelta(0) or first.isoformat() != stamp
            or first > observed_at_utc
            or (receipt["observations_created"] == 1 and first != observed_at_utc)):
        raise ValueError("P320_D1_QUARANTINE_RECEIPT_CLOCK")


def verify_owner_epoch_receipt(receipt: Any, *, proposal: Any, before: Any) -> None:
    """Bind owner epoch success to the exact preflighted append or no-op."""
    if proposal is None:
        expected = {
            "status": "NO_NEW_CLOSED_D1_FRESH_EPOCH_BAR",
            "new_bars": 0,
            "total_bars": (before.last_manifest["total_closed_bars"]
                           if before.last_manifest else 0),
            "drive_objects_created_max": 0,
            "broker_orders": 0,
            "may_publish_buy_sell": False,
        }
    else:
        _, chunk, _, manifest = proposal
        expected = {
            "status": "D1_FRESH_EPOCH_SHA_COMMITTED",
            "new_bars": len(chunk["bars"]),
            "total_bars": manifest["total_closed_bars"],
            "last_native_open_label": manifest["last_native_open_label"],
            "manifest_sha256": digest(manifest),
            "drive_objects_created_max": 1 if before.orphan_chunk else 2,
            "broker_orders": 0,
            "may_publish_buy_sell": False,
        }
    if (type(receipt) is not dict or receipt != expected
            or any(type(receipt.get(k)) is not int for k in (
                "new_bars", "total_bars", "drive_objects_created_max", "broker_orders"))
            or receipt.get("may_publish_buy_sell") is not False):
        raise ValueError("P310_OWNER_EPOCH_RECEIPT_PREVIEW_MISMATCH")


def commit_bound_native(store: Any, batch: Any, archive: Any) -> dict[str, Any]:
    """Recompute the sealed proposal and require its exact commit receipt."""
    plan = plan_native_sealed(batch, previous=archive.last_manifest)
    if plan is None:
        previous = archive.last_manifest
        expected = {
            "status": "NO_NEW_CLOSED_NATIVE_BAR",
            "symbol": batch.symbol, "interval": batch.interval,
            "last_native_open_label": previous["last_native_open_label"] if previous else None,
            "newly_closed_native_bars": 0,
            "total_closed_native_bars": previous["total_closed_native_bars"] if previous else 0,
            "manifest_sha256": digest(previous) if previous else None,
            "drive_objects_created_max": 0, "broker_orders": 0,
        }
    else:
        recovered = bool(archive.uncommitted_chunk_names)
        expected = {
            "status": "RECOVERED_ORPHAN_AND_COMMITTED" if recovered else "NATIVE_BATCH_COMMITTED",
            "symbol": batch.symbol, "interval": batch.interval,
            "last_native_open_label": plan.manifest["last_native_open_label"],
            "newly_closed_native_bars": plan.newly_closed_bars,
            "total_closed_native_bars": plan.manifest["total_closed_native_bars"],
            "manifest_sha256": plan.manifest_sha256,
            "drive_objects_created_max": 1 if recovered else 2,
            "broker_orders": 0,
        }
    receipt = asdict(commit_native_batch(store, batch, expected_state=archive))
    if digest(receipt) != digest(expected):
        raise ValueError("P318_NATIVE_RECEIPT_PREVIEW_MISMATCH")
    return receipt


def main() -> None:
    if (os.environ.get("MFX_REAL_CACHE_ENABLED") != "true"
            or os.environ.get("MFX_V2_BATCH_CACHE_ACCEPTED") != "true"
            or os.environ.get("MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED") != "true"
            or os.environ.get("MFX_NATIVE_INCREMENTAL_WRITER_ACCEPTED") != "true"):
        print("MFX_A04_P59_INCREMENTAL_DISABLED_EXPLICIT_FOUR_GATE")
        return

    # GitHub injects a protected event name; never report a manual
    # acceptance marker for an unattended hourly scheduled run.
    scheduled = os.environ.get("GITHUB_EVENT_NAME") == "schedule"
    owner_rebase_d1 = os.environ.get("MFX_D1_OWNER_REBASE_20261111") == "true"
    owner_cutoff_nov18 = os.environ.get("MFX_D1_OWNER_CUTOFF_20261118") == "true"
    if owner_rebase_d1 and owner_cutoff_nov18:
        raise ValueError("P192_CONFLICTING_D1_EPOCH_SELECTION")
    owner_epoch_d1 = owner_rebase_d1 or owner_cutoff_nov18
    # P171 is a preserved immutable prior epoch. P192 uses a distinct Drive
    # namespace and consumes no D1 rows before 18 Nov Sydney local.
    epoch_store_type = PrivateD1Nov18Store if owner_cutoff_nov18 else PrivateD1FreshEpochStore
    epoch_audit = audit_nov18_epoch if owner_cutoff_nov18 else audit_fresh_epoch
    epoch_plan_fetch = plan_nov18_fetch if owner_cutoff_nov18 else plan_fresh_epoch_fetch
    epoch_plan_seal = plan_nov18_seal if owner_cutoff_nov18 else plan_fresh_epoch_seal
    epoch_commit = commit_nov18_epoch if owner_cutoff_nov18 else commit_fresh_epoch
    key, auth, cap = _settings()
    now = datetime.now(timezone.utc)
    session = _session(auth)
    archives: list[tuple[str, Any, Any, Any]] = []
    sha_verified_recent: dict[str, Any] = {}
    fresh_d1_store: Any = None
    fresh_d1_state: Any = None
    fresh_d1_origin: str | None = None
    for interval in NATIVE_INTERVALS:
        store = PrivateNativeDriveStore(session,symbol=SYMBOL,interval=interval)
        # Mirror the ALREADY scheduled full native archive SHA reads in
        # bounded memory. No additional Drive request, vendor price call or
        # change to original writer's commit store/append semantics.
        if type(store) is PrivateNativeDriveStore:
            # Real, pinned GitHub OAuth Drive adapter only. Tests that
            # deliberately replace this store with scripted doubles retain
            # the exact original P0.59 auditor API/call sequence.
            witness = NativeAuditReadThroughWitness(store)
            archive = audit_native_archive(
                witness, symbol=SYMBOL, interval=interval)
            sha_verified_recent[interval] = witness.verified_recent_rows(
                archive, symbol=SYMBOL, interval=interval)
        else:
            archive = audit_native_archive(
                store, symbol=SYMBOL, interval=interval)
        if archive.uncommitted_chunk_names:
            # One orphan might be recoverable in the legacy writer, but
            # this *incremental* approval does not allow ambiguous resume.
            raise ValueError("P059_ORPHAN_REQUIRES_SEPARATE_RECOVERY")
        if interval == "1day" and owner_epoch_d1:
            # Old SHA archive stays strictly read-only. Only the separate
            # owner-requested epoch may be fed from a NEW provider request.
            if archive.last_manifest is None:
                raise ValueError("P171_ORIGINAL_D1_ARCHIVE_REQUIRED")
            fresh_d1_origin = digest(archive.last_manifest)
            fresh_d1_store = epoch_store_type(session)
            fresh_d1_state = epoch_audit(
                fresh_d1_store, origin_v1_sha=fresh_d1_origin)
            req = epoch_plan_fetch(state=fresh_d1_state, now_utc=now)
            active_last = (fresh_d1_state.last_manifest["last_native_open_label"]
                           if fresh_d1_state.last_manifest else None)
            expected = (now-timedelta(minutes=2,seconds=15)).astimezone(
                ZoneInfo("Australia/Sydney")).date()-timedelta(days=1)
            plan = IncrementalFetchPlan(
                symbol=SYMBOL,interval=interval,
                status=(("P192_D1_20261118_FETCH_REQUIRED" if owner_cutoff_nov18
                         else "P171_D1_FRESH_EPOCH_REFETCH_REQUIRED") if req
                        else "NO_NEW_CLOSED_SLOT_NO_VENDOR_CALL"),
                request=req,last_native_open_label=active_last,
                latest_expected_closed_label=expected.isoformat(),
                calendar_slots_behind=(
                    (expected-date.fromisoformat(active_last)).days
                    if active_last else 0),
                overlap_bar_count=(
                    len(fresh_d1_state.last_manifest["recent_native_bar_index"])
                    if fresh_d1_state.last_manifest else 0),
                provider_requests_planned=1 if req else 0,
            )
        else:
            plan = plan_native_fetch(
                interval=interval, previous=archive.last_manifest, now_utc=now)
        archives.append((interval,store,archive,plan))
    # Audit BOTH scopes before vendor usage/price calls. Capacity is a
    # hard bounded SHA-auditor constraint, not available Drive quota.
    # Fail all due intervals before spending credits if either cannot
    # safely accept one more immutable Chunk+Manifest pair.
    for interval,_,archive,plan in archives:
        if not plan.provider_requests_planned:
            continue
        if interval == "1day" and owner_epoch_d1:
            # The original V1 archive is read-only here. Reserve slots in
            # the selected, independently audited epoch, not the frozen V1.
            if fresh_d1_state is None:
                raise ValueError("P305_OWNER_EPOCH_CAPACITY_STATE_MISSING")
            m, c = fresh_d1_state.manifests, fresh_d1_state.chunks
            orphan = fresh_d1_state.orphan_chunk
            if (type(m) is not int or type(c) is not int
                    or not 0 <= m <= MAX_NATIVE_FILES
                    or not 0 <= c <= MAX_NATIVE_FILES
                    or c != m + int(orphan is not None)
                    or (orphan is not None and
                        (type(orphan) is not str or not orphan))):
                raise ValueError("P305_OWNER_EPOCH_CAPACITY_STATE_INVALID")
            if (m >= MAX_NATIVE_FILES
                    or c >= MAX_NATIVE_FILES + int(orphan is not None)):
                raise ValueError("P305_OWNER_EPOCH_CAPACITY_EXHAUSTED_NO_VENDOR_CALL")
        elif native_append_slots_remaining(archive) < 1:
            raise ValueError("P063_NATIVE_CAPACITY_EXHAUSTED_NO_VENDOR_CALL")
    due = [a for a in archives if a[3].provider_requests_planned]
    if not due:
        print("MFX_A04_P59_NATIVE_NO_NEW_CLOSED_SLOTS_ZERO_VENDOR_CALLS")
        print(json.dumps({
            "status":"NO_NATIVE_CLOSED_SLOTS_DUE",
            "provider_price_requests":0,"provider_usage_requests":0,
            "drive_writes":0,"broker_orders":0,
            "automatic_native_schedule_activated":scheduled,
            "execution_mode":"hourly_schedule" if scheduled else "manual",
        },sort_keys=True))
        return

    # The usage API itself consumes credits. Conservatively reserve budget
    # for all price calls AND up to one usage call per selected interval.
    used,limit = _usage(key)
    ok,threshold = quota_headroom(used,limit,cap)
    if not ok or used+(2*len(due))+1 > threshold:
        print("MFX_A04_P59_NATIVE_QUOTA_NO_PRICE_REQUESTS")
        print(json.dumps({
            "status":"NOT_EXECUTED_INSUFFICIENT_QUOTA_HEADROOM",
            "price_requests":0,"drive_writes":0,"broker_orders":0,
            "automatic_native_schedule_activated":scheduled,
            "execution_mode":"hourly_schedule" if scheduled else "manual",
        },sort_keys=True))
        return

    prepared: list[tuple[str,Any,Any,Any]] = []
    quarantined_d1: dict[str, Any] | None = None
    quarantined_d1_source: tuple[Any,Any,Any] | None = None
    new_epoch_d1_batch: Any = None
    new_epoch_d1_plan: Any = None
    p183_p171_hold: dict[str, Any] | None = None
    p202_p192_hold: dict[str, Any] | None = None
    for idx, (interval,store,archive,plan) in enumerate(due):
        if idx:
            current,maximum = _usage(key)
            accepted,limit_now = quota_headroom(current,maximum,cap)
            if not accepted or current+2 > limit_now:
                raise ValueError("P059_QUOTA_RECHECK_FAILS_BEFORE_ANY_DRIVE_WRITE")
        assert plan.request is not None
        envelope = _read_payload(
            TIME_SERIES_URL,{**plan.request,"apikey":key})
        batch = parse_native_forex(
            envelope,symbol=SYMBOL,interval=interval,now_utc=now,
            requested_timezone="UTC" if interval=="4h" else None)
        if interval=="1day" and owner_epoch_d1:
            if fresh_d1_state is None or fresh_d1_origin is None:
                raise ValueError("P171_MISSING_REBASE_SOURCE_AUDIT")
            # Owner epoch uses a distinct planner; do not let its response
            # exceed the exact requested window or enter forensic paths first.
            if (type(batch.incomplete_excluded) is not int
                    or batch.incomplete_excluded < 0
                    or len(batch.closed_bars) + batch.incomplete_excluded >
                    int(plan.request["outputsize"])):
                raise ValueError("P304_OWNER_EPOCH_SOURCE_EXCEEDS_REQUEST_WINDOW")
            try:
                new_epoch_d1_plan = epoch_plan_seal(
                    batch,state=fresh_d1_state,
                    origin_v1_sha=fresh_d1_origin,now_utc=now)
            except ValueError as error:
                # P0.200: original owner P192 remains hard-stop with its
                # IMMUTABLE 18-Nov SHA on any overlap mismatch. Independently
                # re-GET only the already-full-SHA-audited sealed chunk and
                # compare in memory with the SAME fetched D1 provider batch.
                # NEVER print raw bars, SHA/label fingerprints or secrets.
                if (owner_cutoff_nov18 and str(error) ==
                        "P192_NEW_EPOCH_OVERLAP_REVISION_QUARANTINE"):
                    try:
                        if (fresh_d1_state.last_manifest is None
                                or fresh_d1_store is None):
                            raise ValueError("P200_SOURCE_NOT_AUDITED")
                        manifest = fresh_d1_state.last_manifest
                        sealed_chunk = fresh_d1_store.read(
                            "chunk", manifest["chunk_name"],
                        )
                        p200_public = diagnose_p192_owner_overlap(
                            state=fresh_d1_state,
                            sealed_chunk=sealed_chunk,
                            refetched=batch,
                            origin_v1_sha=fresh_d1_origin,
                        )
                    except (KeyError, TypeError, ValueError):
                        print("MFX_P200_P192_D1_FORENSICS_UNAVAILABLE_STILL_HELD")
                    else:
                        # P0.204: model a PRIVATE owner-review SHA pair using
                        # exactly the SAME independently SHA-audited chunk
                        # and SAME refused provider batch. Never serialize
                        # the private proposal, raw prices or source hashes.
                        # This does not accept/rebase D1, write cache, or
                        # alter the original fail-closed P192 exception.
                        if (p200_public["conflict_classification"]
                                == "NUMERIC_OHLC_VALUE_CHANGED"
                                and p200_public["overlap_sha_changed_count"] == 1
                                and p200_public["overlap_missing_count"] == 0):
                            try:
                                p204_private = build_p192_revision_review(
                                    state=fresh_d1_state,
                                    sealed_chunk=sealed_chunk,
                                    refetched=batch,
                                    origin_v1_sha=fresh_d1_origin,
                                    runner_observed_utc=now,
                                )
                                p204_public = public_p192_revision_review(
                                    p204_private)
                            except (KeyError, TypeError, ValueError):
                                print("MFX_P204_P192_REVIEW_UNAVAILABLE_D1_HELD")
                            else:
                                print("MFX_P204_P192_REDACTED_OWNER_REVIEW_ONLY")
                                print(json.dumps(p204_public, sort_keys=True))
                                # P0.207: use the SAME already fetched CLOSED
                                # D1 batch and verified PRIVATE P204 review.
                                # Research fork exists ONLY in process memory;
                                # never write/replace P192, print raw prices,
                                # SHA or session labels, or approve signals.
                                try:
                                    p207_private = build_p192_disjoint_research_fork(
                                        state=fresh_d1_state,
                                        refetched=batch,
                                        validated_review=p204_private,
                                        now_utc=now,
                                    )
                                    p207_safe = p207_private.public_summary()
                                except (KeyError, TypeError, ValueError):
                                    print("MFX_P207_REVISED_D1_FORK_UNAVAILABLE_STILL_HELD")
                                else:
                                    print("MFX_P207_P192_REVISED_D1_FORK_INMEMORY_ONLY")
                                    print(json.dumps(p207_safe, sort_keys=True))
                                    # P0.208: owner approved PREPARATION ONLY.
                                    # Draft a distinct SHA/versioned namespace
                                    # outline in RAM from SAME refetched D1.
                                    # Never allocate a Drive folder or write
                                    # price data, source version or a manifest.
                                    try:
                                        p208_private = prepare_disjoint_p192_revision_vintage(
                                            fork=p207_private,
                                            state=fresh_d1_state,
                                            refetched=batch,
                                            validated_review=p204_private,
                                            now_utc=now,
                                        )
                                        p208_safe = p208_private.public_summary()
                                    except (KeyError, TypeError, ValueError):
                                        print("MFX_P208_D1_VINTAGE_DRYRUN_UNAVAILABLE_STILL_HELD")
                                    else:
                                        print("MFX_P208_D1_REVISED_VINTAGE_DRYRUN_NO_STORAGE")
                                        print(json.dumps(p208_safe, sort_keys=True))
                                        # P209: owner standing cache approval.
                                        # Preserve the original D1 hold and H4
                                        # isolation even if sidecar I/O fails.
                                        try:
                                            p209_safe = cache_revised_d1_snapshot(
                                                PrivateP209D1Store(session),
                                                proposal=p208_private,
                                                fork=p207_private,
                                                state=fresh_d1_state,
                                                refetched=batch,
                                                validated_review=p204_private,
                                                now_utc=now,
                                            )
                                        except Exception:
                                            # Never expose raw vendor/Drive errors
                                            # from this private sidecar path.
                                            print("MFX_P209_PRIVATE_SNAPSHOT_FAILED_D1_HELD")
                                        else:
                                            print("MFX_P209_PRIVATE_D1_SNAPSHOT_SHA_READBACK")
                                            print(json.dumps(p209_safe, sort_keys=True))
                        print("MFX_P200_P192_D1_SHA_DIFF_REDACTED_NO_COMMIT")
                        print(json.dumps(p200_public, sort_keys=True))
                        # P0.202: only an independently prepared, validated
                        # H4 interval can survive this EXACT known P192
                        # 18-Nov owner D1 numeric SHA quarantine. The full
                        # P192+D1/H4 original archives will be reaudited
                        # again before the unrelated H4 append. D1 stays RED.
                        if (eligible_p192_h4_only(
                                p200_public, fresh_d1_state)
                                and len(prepared) == 1
                                and prepared[0][0] == "4h"
                                and new_epoch_d1_batch is None):
                            p202_p192_hold = p200_public
                            continue
                # P0.180: classify the already fetched P171 source overlap.
                # The original quarantine stays FAIL-CLOSED and no writes.
                if (owner_rebase_d1 and
                        str(error) == "P171_NEW_EPOCH_OVERLAP_REVISION_QUARANTINE"):
                    try:
                        diagnosed = diagnose_p171_overlap_source(
                            batch, state=fresh_d1_state)
                    except (KeyError, TypeError, ValueError):
                        print("MFX_P180_DIAGNOSTIC_UNAVAILABLE_FAIL_CLOSED")
                    else:
                        print("MFX_P180_D1_OVERLAP_SHA_DIAGNOSED_FAIL_CLOSED")
                        print(json.dumps(diagnosed, sort_keys=True))
                        # P0.190: transform the SAME already-fetched D1
                        # version into the existing P185 private owner-review
                        # candidate, emit ONLY its separately validated
                        # redacted projection. The candidate's private label,
                        # price fingerprints and archive SHA NEVER reach logs.
                        # A P185 review failure changes neither D1's HOLD nor
                        # the already independent P183 H4-only decision.
                        if (diagnosed["conflict_classification"]
                                == "CHANGED_OVERLAP_SHA"
                                and diagnosed["overlap_sha_changed_count"] == 1
                                and diagnosed["overlap_labels_missing_count"] == 0):
                            try:
                                p185_private = build_p171_revision_review(
                                    state=fresh_d1_state, refetched=batch,
                                    runner_observed_utc=now)
                                p185_public = public_p171_revision_review(
                                    p185_private)
                            except (KeyError, TypeError, ValueError):
                                print("MFX_P190_P185_REVIEW_UNAVAILABLE_D1_HELD")
                            else:
                                print("MFX_P190_P185_REDACTED_OWNER_REVIEW_ONLY")
                                print(json.dumps(p185_public, sort_keys=True))
                        # Only H4 may append on an already SHA-audited,
                        # single-changed-SHA P171 D1 source. No D1 admission.
                        if (eligible_for_h4_only(diagnosed, fresh_d1_state)
                                and len(prepared)==1
                                and prepared[0][0]=="4h"
                                and new_epoch_d1_batch is None):
                            p183_p171_hold=diagnosed
                            continue
                raise
            new_epoch_d1_batch = batch
            continue
        try:
            validate_incremental_source(
                batch, previous=archive.last_manifest, plan=plan)
        except ValueError as error:
            # Reuse the ALREADY fetched provider batch and SHA-only index
            # to explain a quarantine. No extra vendor/Drive request, no
            # price/secret logging, no trading and no override of P0.59.
            diagnostic: dict[str, Any] | None = None
            if str(error) in QUARANTINE_CODES and archive.last_manifest is not None:
                try:
                    if interval in sha_verified_recent:
                        diagnostic = classify_stored_vs_refetched_native(
                            previous=archive.last_manifest,
                            old_verified=sha_verified_recent[interval],
                            fresh=batch, quarantine_error=str(error),
                        )
                    else:
                        # Scripted/legacy store doubles never claim real
                        # previous raw source forensic custody.
                        diagnostic = summarize_native_revision_quarantine(
                            previous=archive.last_manifest, batch=batch,
                            error_code=str(error),
                        )
                except (KeyError, TypeError, ValueError):
                    print("MFX_P059_NATIVE_OVERLAP_DIAGNOSTIC_UNAVAILABLE_FAIL_CLOSED")
                else:
                    print("MFX_P059_NATIVE_OVERLAP_QUARANTINED_NO_DRIVE_WRITE")
                    if interval in sha_verified_recent:
                        print("MFX_P059_NATIVE_OVERLAP_FORENSICS_NO_DRIVE_WRITE")
                    print(json.dumps(diagnostic, sort_keys=True))
            # P0.168: only this documented, independently old-SHA-verified
            # D1 incident can isolate the OTHER native TF (H4). The normal
            # all-or-nothing source quarantine is unchanged for every other
            # failure, including forged metadata or another D1 correction.
            # Never authorize D1 writes, D1 source promotion or signal.
            if (interval == "1day"
                    and str(error) == "P059_SOURCE_NATIVE_REVISION_QUARANTINE"
                    and "1day" in sha_verified_recent
                    and _confirmed_known_d1_hold(diagnostic)
                    and (not prepared or (
                        len(prepared) == 1
                        and prepared[0][0] == "4h"
                        and plan_native_sealed(
                            prepared[0][1],
                            previous=prepared[0][3].last_manifest
                        ) is not None))):
                quarantined_d1 = diagnostic
                quarantined_d1_source = (
                    archive.last_manifest, sha_verified_recent["1day"],
                    batch,
                )
                continue
            raise
        proposal = plan_native_sealed(batch,previous=archive.last_manifest)
        if proposal is not None:
            verify_native_sealed(proposal,previous=archive.last_manifest)
        prepared.append((interval,batch,store,archive))

    # Second preflight protects against provider request delays. In the
    # isolated branch, audit BOTH native histories again before touching H4:
    # even an external D1 change must stop an unrelated H4 append.
    if owner_epoch_d1:
        to_reaudit = [(interval,store,archive)
                      for interval,store,archive,_ in archives]
    elif quarantined_d1 is not None:
        to_reaudit = [
            (interval,store,archive)
            for interval,store,archive,_ in archives
        ]
    else:
        # P0.59's original tuples are (interval,batch,store,archive).
        # Preserve the original normal path and its existing regression QA.
        to_reaudit = [
            (interval,store,archive)
            for interval,_,store,archive in prepared
        ]
    for interval,store,archive in to_reaudit:
        state = audit_native_archive(
            store,symbol=SYMBOL,interval=interval)
        if not _same_audited_state(state, archive):
            raise ValueError("P059_NATIVE_ARCHIVE_CHANGED_DURING_FETCH")

    if p202_p192_hold is not None:
        # FULL H4 and frozen original D1 SHA were rechecked above. The
        # owner P192 epoch is independently and fully re-read immediately
        # before any unrelated H4 append. No D1 source is ever admitted.
        if (not owner_cutoff_nov18 or owner_rebase_d1
                or fresh_d1_store is None or fresh_d1_state is None
                or fresh_d1_origin is None
                or new_epoch_d1_batch is not None
                or len(prepared) != 1 or prepared[0][0] != "4h"
                or not eligible_p192_h4_only(
                    p202_p192_hold, fresh_d1_state)):
            raise ValueError("P202_UNAUTHORIZED_P192_H4_ISOLATION")
        if not _same_audited_state(audit_nov18_epoch(
                fresh_d1_store, origin_v1_sha=fresh_d1_origin
        ), fresh_d1_state):
            raise ValueError("P202_P192_EPOCH_CHANGED_BEFORE_H4")
        _, h4_batch, h4_store, h4_archive = prepared[0]
        h4_plan = plan_native_sealed(
            h4_batch, previous=h4_archive.last_manifest)
        if h4_plan is None or h4_plan.newly_closed_bars < 1:
            raise ValueError("P202_H4_WITHOUT_NEW_CLOSED_VALIDATED_CANDLE")
        verify_native_sealed(h4_plan, previous=h4_archive.last_manifest)
        # Original SHA-addressed H4 append/readback only; no new H4 API call.
        receipt = commit_bound_native(h4_store, h4_batch, h4_archive)
        summary = summarize_incremental_receipts([receipt])
        if (receipt["interval"] != "4h"
                or receipt["newly_closed_native_bars"] < 1):
            raise ValueError("P202_INVALID_H4_SHA_COMMIT_RECEIPT")
        print("MFX_P202_H4_ONLY_P192_D1_NUMERIC_REVISED_STILL_HELD_RED")
        print(json.dumps({
            **summary, "schema": P202_VERSION,
            "h4_newly_closed_bars": receipt["newly_closed_native_bars"],
            "h4_drive_objects_created_max":
                receipt["drive_objects_created_max"],
            "d1_numeric_ohlc_revision_observed_only": True,
            "d1_overlap_changed_sha_count": 1,
            "owner_p192_d1_canonical_writes": 0,
            "p171_legacy_d1_canonical_writes": 0,
            "h4_does_not_approve_d1": True,
            "d1_hold_persists": True,
            "source_numeric_signals_approved": False,
            "may_publish_buy_sell": False,
            "broker_orders": 0,
            "automatic_native_schedule_activated": scheduled,
        }, sort_keys=True))
        # Do not hide the unresolved D1 incident behind a green workflow.
        raise ValueError("P192_NEW_EPOCH_OVERLAP_REVISION_QUARANTINE")

    if p183_p171_hold is not None:
        # Original H4 + original D1 full archival SHA re-audited above.
        # The independently stored P171 fresh D1 epoch needs its own
        # additional full SHA readback before ANY unrelated H4 write.
        if (not owner_rebase_d1 or fresh_d1_store is None
                or fresh_d1_state is None or fresh_d1_origin is None
                or new_epoch_d1_batch is not None
                or len(prepared)!=1 or prepared[0][0]!="4h"
                or not eligible_for_h4_only(p183_p171_hold,fresh_d1_state)):
            raise ValueError("P183_UNAUTHORIZED_SOURCE_OR_SCOPE")
        if not _same_audited_state(audit_fresh_epoch(
                fresh_d1_store,origin_v1_sha=fresh_d1_origin
        ), fresh_d1_state):
            raise ValueError("P183_FRESH_D1_PARENT_CHANGED_BEFORE_H4")
        _,h4_batch,h4_store,h4_archive=prepared[0]
        h4_plan=plan_native_sealed(
            h4_batch,previous=h4_archive.last_manifest)
        if h4_plan is None or h4_plan.newly_closed_bars<1:
            raise ValueError("P183_H4_WITHOUT_NEW_VALIDATED_CANDLE")
        verify_native_sealed(
            h4_plan,previous=h4_archive.last_manifest)
        # Only original content-addressed H4 chunk+manifest writer, with
        # its own pre-write archive audit and independent SHA readback.
        receipt=commit_bound_native(h4_store, h4_batch, h4_archive)
        summary=summarize_incremental_receipts([receipt])
        if receipt["interval"]!="4h" or receipt["newly_closed_native_bars"]<1:
            raise ValueError("P183_INVALID_H4_COMMIT_RECEIPT")
        print("MFX_P183_H4_ONLY_P171_D1_CHANGED_SHA_STILL_HELD_RED")
        print(json.dumps({
            **summary,"schema":P183_VERSION,
            "h4_newly_closed_bars":receipt["newly_closed_native_bars"],
            "h4_drive_objects_created_max":receipt["drive_objects_created_max"],
            "d1_conflict_classification":
                p183_p171_hold["conflict_classification"],
            "p171_d1_old_writes":0,"p171_d1_fresh_writes":0,
            "p171_d1_hold_persists":True,
            "h4_does_not_approve_d1":True,
            "source_numeric_signals_approved":False,
            "may_publish_buy_sell":False,
            "broker_orders":0,
            "automatic_native_schedule_activated":scheduled,
        },sort_keys=True))
        # Deliberate failed workflow: corrected D1 remains held.
        raise ValueError("P171_NEW_EPOCH_OVERLAP_REVISION_QUARANTINE")

    if quarantined_d1 is not None:
        # The fresh D1 response was ALREADY fetched and independently
        # compared against the full-SHA-attested original. Preserve its raw
        # bytes in a disjoint, SHA-addressed quarantine-only namespace.
        # This is a RUNNER observation, NOT a publisher first-known stamp.
        if quarantined_d1_source is None:
            raise ValueError("P169_NO_SHA_AUDITED_D1_SOURCE_TO_STAGE")
        original, old_sha_rows, fresh = quarantined_d1_source
        staging = stage_d1_quarantine_snapshot(
            PrivateD1QuarantineStore(session), previous=original,
            sha_verified_recent=old_sha_rows, refetched=fresh,
            observed_at_utc=now,
        )
        verify_legacy_quarantine_receipt(
            staging, closed_bars=len(fresh.closed_bars), observed_at_utc=now)
        # Existing independent H4 path can still append with the ORIGINAL
        # immutable 2-object readback writer; no H4 vendor-call increase.
        h4_summary: dict[str, Any] = {
            "status": "NO_NEW_CLOSED_H4_SLOT",
            "total_newly_closed_native_bars": 0,
            "h4_drive_objects_created_max": 0,
            "h4_newly_closed_bars": 0,
        }
        if prepared:
            h4_tf,h4_batch,h4_store,h4_archive = prepared[0]
            if h4_tf != "4h":
                raise ValueError("P168_H4_ISOLATION_SCOPE_DENIED")
            h4_receipt = commit_bound_native(h4_store, h4_batch, h4_archive)
            summary = summarize_incremental_receipts([h4_receipt])
            h4_summary = {
                **summary,
                "h4_drive_objects_created_max":
                    h4_receipt["drive_objects_created_max"],
                "h4_newly_closed_bars":
                    h4_receipt["newly_closed_native_bars"],
            }
        print("MFX_P169_D1_QUARANTINE_OBSERVATION_SHA_READBACK")
        print("MFX_P168_H4_ISOLATED_D1_STILL_QUARANTINED_NONZERO")
        print(json.dumps({
            **h4_summary,
            "d1_quarantine": staging,
            "source_d1_status": "P059_SOURCE_NATIVE_REVISION_QUARANTINE",
            "source_d1_incident": KNOWN_D1_INCIDENT_LABEL,
            "d1_drive_writes": 0,
            "source_numeric_signals_approved": False,
            "no_broker_execution": True,
            "h4_append_does_not_clear_d1_hold": True,
            "automatic_native_schedule_activated": scheduled,
            "execution_mode": "hourly_schedule" if scheduled else "manual",
        }, sort_keys=True))
        # KEEP THE SCHEDULED JOB RED until D1 is independently resolved:
        # separate observations never authorize canonical D1 or signals.
        raise ValueError("P059_SOURCE_NATIVE_REVISION_QUARANTINE")

    if owner_epoch_d1:
        if fresh_d1_store is None or fresh_d1_state is None or fresh_d1_origin is None:
            raise ValueError("P171_D1_REBASE_STATE_REQUIRED")
        if not _same_audited_state(epoch_audit(
                fresh_d1_store, origin_v1_sha=fresh_d1_origin), fresh_d1_state):
            raise ValueError("P171_D1_EPOCH_CHANGED_DURING_FETCH")
        receipts = [commit_bound_native(store, batch, archive)
                    for _,batch,store,archive in prepared]
        d1_receipt = (epoch_commit(
            fresh_d1_store,batch=new_epoch_d1_batch,
            origin_v1_sha=fresh_d1_origin,now_utc=now,
            expected_state=fresh_d1_state)
            if new_epoch_d1_batch is not None else {
                "status":"D1_EPOCH_NOT_DUE",
                "new_bars":0,"drive_objects_created_max":0})
        if new_epoch_d1_batch is not None:
            verify_owner_epoch_receipt(d1_receipt, proposal=new_epoch_d1_plan,
                                       before=fresh_d1_state)
        if receipts:
            summarize_incremental_receipts(receipts)
        print("MFX_P192_D1_20261118_OWNER_CUTOFF_SHA_READBACK_PASS"
              if owner_cutoff_nov18 else
              "MFX_P171_D1_OWNER_FRESH_EPOCH_SHA_READBACK_PASS")
        print(json.dumps({
            "status":("P192_D1_20261118_EPOCH_SEPARATE_FROM_ALL_PREVIOUS_D1"
                      if owner_cutoff_nov18 else
                      "P171_D1_FRESH_EPOCH_SEPARATE_FROM_IMMUTABLE_V1"),
            "owner_d1_cutoff_local_date":(
                "2026-11-18" if owner_cutoff_nov18 else "2026-11-11"),
            "pre_cutoff_d1_admitted_into_new_epoch":False,
            "p171_epoch_preserved_unmodified":True,
            "d1":d1_receipt,
            "h4":receipts,
            "old_d1_manifest_sha_preserved":fresh_d1_origin,
            "old_d1_drive_writes":0,
            "old_d1_20261111_not_selected_as_epoch_source":True,
            "fresh_d1_provider_calls":int(new_epoch_d1_batch is not None),
            "d1_source_time_quality":"RUNNER_OBSERVED_NOT_VENDOR_FIRST_KNOWN",
            "m5_cache_modified":False,
            "approved_numeric_signals":False,
            "broker_orders":0,
            "automatic_native_schedule_activated":scheduled,
        },sort_keys=True))
        return
    receipts = [commit_bound_native(store, batch, archive)
                for _,batch,store,archive in prepared]
    summary = summarize_incremental_receipts(receipts)
    print("MFX_A04_P64_HOURLY_NATIVE_INCREMENTAL_SHA_READBACK_PASS"
          if scheduled
          else "MFX_A04_P59_NATIVE_INCREMENTAL_MANUAL_SHA_READBACK_PASS")
    print(json.dumps({
        **summary,
        "results":receipts,"source":"TWELVE_DATA_COMPOSITE_MID",
        "provider_price_requests":len(due),
        "provider_usage_requests":len(due),
        "requested_outputsize_by_interval":{
            interval:int(plan.request["outputsize"])
            for interval,_,_,plan in due if plan.request is not None},
        "intervals_skipped_no_new_closed_slot":[
            interval for interval,_,_,plan in archives
            if plan.provider_requests_planned == 0],
        "m5_cache_modified":False,"broker_orders":0,
        "source_numeric_signals_approved":False,
        "automatic_native_schedule_activated":scheduled,
        "execution_mode":"hourly_schedule" if scheduled else "manual",
    },sort_keys=True))


if __name__ == "__main__":
    main()
