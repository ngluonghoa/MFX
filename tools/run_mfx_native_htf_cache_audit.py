"""MFX A04/P0.58 — source-native EUR/USD H4+D1 private Drive READ-ONLY audit.

Full bounded per-interval sealed SHA/parent chain audit; calendar-lag is
observation-only because neither an FX session calendar nor periodic H4/D1
writer has been accepted. No Twelve Data API, Drive mutation, signal, broker.
"""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import json
import os
from typing import Any
from zoneinfo import ZoneInfo

from mfx_cache.td_m5_codec import digest
from mfx_cache.native_htf_archive import plan_native_sealed, verify_native_sealed
from mfx_cache.native_d1_quarantine_stage import PrivateD1QuarantineStore
from mfx_cache.native_d1_quarantine_readonly import audit_d1_quarantine_readonly
from mfx_cache.native_d1_fresh_epoch import (
    PrivateD1FreshEpochStore, audit_fresh_epoch,
)
from mfx_cache.native_d1_epoch_20261118 import (
    PrivateD1FreshEpochStore as PrivateD1Nov18Store,
    audit_fresh_epoch as audit_nov18_epoch,
)
from mfx_cache.native_htf_incremental import SOURCE_PUBLICATION_BUFFER
from mfx_research.p193_owner_nov18_active_d1_reader import (
    SOURCE_VERSION as P193_SOURCE_VERSION,
    read_p192_owner_d1_epoch,
)
from tools.mfx_native_htf_drive_seal import (
    MAX_NATIVE_FILES, NativeArchiveState, PrivateNativeDriveStore,
    audit_native_archive, inspect_native_orphan, native_append_slots_remaining,
    _batch_from_chunk,
)
from tools.run_a04_p45_cloud_twelve_data_cache import (
    _drive_auth_info, _require_oauth_cache_folders, _session,
)

SYMBOL = "EUR/USD"
INTERVALS = ("4h", "1day")
UTC = timezone.utc

# P0.73: read-only operational lead time for the EXISTING hard 256-per-
# bucket native archive cap. These are observation tiers, not scheduled
# cleanup, storage growth, price requests, or authorization to append.
CAPACITY_EARLY_REVIEW_SLOTS = 64
CAPACITY_URGENT_REVIEW_SLOTS = 16


def native_capacity_readonly_receipt(state: NativeArchiveState) -> dict[str, Any]:
    """Report remaining native Chunk+Manifest *pairs*, not candles or time."""
    remaining = native_append_slots_remaining(state)
    if remaining == 0:
        status = "AT_LIMIT_NEXT_APPEND_FAILS_CLOSED"
    elif remaining <= CAPACITY_URGENT_REVIEW_SLOTS:
        status = "URGENT_SCALING_REVIEW_ONLY"
    elif remaining <= CAPACITY_EARLY_REVIEW_SLOTS:
        status = "EARLY_SCALING_REVIEW_ONLY"
    else:
        status = "WITHIN_CURRENT_BOUND"
    return {
        "native_archive_max_files_per_bucket": MAX_NATIVE_FILES,
        "native_archive_append_pairs_remaining": remaining,
        "native_archive_capacity_status": status,
        "native_archive_capacity_observation_only": True,
        "native_archive_capacity_is_not_market_session_forecast": True,
        "native_archive_auto_expansion_authorized": False,
    }


def _now_utc(instant: datetime) -> None:
    if (type(instant) is not datetime or instant.tzinfo is None
            or instant.utcoffset() != timedelta(0)):
        raise ValueError("P058_AUDIT_REQUIRES_UTC")


def h4_orphan_review_fingerprint(
    store: Any, state: NativeArchiveState, *, now_utc: datetime,
) -> str | None:
    """Redacted candidate identity only; never a recovery authorization."""
    try:
        _now_utc(now_utc)
        if (type(state) is not NativeArchiveState
                or type(state.last_manifest) is not dict
                or type(state.latest_manifest_name) is not str
                or type(state.uncommitted_chunk_names) is not tuple
                or len(state.uncommitted_chunk_names) != 1
                or type(state.manifest_count) is not int
                or type(state.chunk_count) is not int
                or state.chunk_count != state.manifest_count + 1
                or native_append_slots_remaining(
                    state, reuse_existing_orphan=True) < 1):
            return None
        name = state.uncommitted_chunk_names[0]
        raw = store.read("chunk", name)
        batch = _batch_from_chunk(raw)
        plan = plan_native_sealed(batch, previous=state.last_manifest)
        if (plan is None or plan.symbol != SYMBOL or plan.interval != "4h"
                or plan.chunk_name != name or digest(raw) != plan.chunk_sha256
                or digest(plan.chunk) != plan.chunk_sha256):
            return None
        verify_native_sealed(plan, previous=state.last_manifest)
        for bar in batch.closed_bars:
            opened = datetime.strptime(
                bar.native_open_label, "%Y-%m-%d %H:%M:%S").replace(tzinfo=UTC)
            if opened + timedelta(hours=4) + SOURCE_PUBLICATION_BUFFER > now_utc:
                return None
        parent_sha = digest(state.last_manifest)
        if (digest(store.read("manifest", state.latest_manifest_name)) != parent_sha
                or digest(store.read("chunk", name)) != plan.chunk_sha256
                or plan.manifest_name in store.list_names("manifest")):
            return None
        return digest({
            "schema": "MFX_H4_ORPHAN_REVIEW_V1",
            "symbol": SYMBOL, "interval": "4h",
            "manifest_count": state.manifest_count, "chunk_count": state.chunk_count,
            "parent_sha256": parent_sha, "chunk_sha256": plan.chunk_sha256,
            "candidate_manifest_sha256": plan.manifest_sha256,
        })
    except Exception:
        # No raw values, IDs or exceptions in supplementary diagnostics.
        return None


def audit_native_cache(
    store: Any, *, interval: str, now_utc: datetime,
) -> dict[str, Any]:
    """Full content-addressed readback, with *observational* lag, no writes.

    The archive verifier checks all available historical manifests/chunks and
    rejects mutated content, broken SHA/parent links, mismatched native
    source/time semantics and duplicate items. Fail closed for one orphan,
    too: an hourly read-only audit has no recovery write authorization.
    """
    _now_utc(now_utc)
    if interval not in INTERVALS:
        raise ValueError("P058_NATIVE_INTERVAL_NOT_ALLOWED")
    state = audit_native_archive(store, symbol=SYMBOL, interval=interval)
    if state.last_manifest is None or state.manifest_count < 1:
        raise ValueError("P058_NATIVE_CACHE_NOT_BOOTSTRAPPED")
    if state.uncommitted_chunk_names:
        orphan_status = inspect_native_orphan(
            store, state, symbol=SYMBOL, interval=interval)
        fingerprint = (
            h4_orphan_review_fingerprint(store, state, now_utc=now_utc)
            if interval == "4h" and
            orphan_status == "ORPHAN_RECONSTRUCTS_AT_OBSERVED_PARENT"
            else None)
        print("MFX_P329_NATIVE_ORPHAN_READONLY_DIAGNOSTIC " + json.dumps({
            "interval": interval,
            "manifest_count": state.manifest_count,
            "chunk_count": state.chunk_count,
            "uncommitted_chunks": len(state.uncommitted_chunk_names),
            "orphan_status": orphan_status,
            "h4_recovery_review_fingerprint_sha256": fingerprint,
            "h4_review_candidate_publication_eligible": fingerprint is not None,
            "observed_parent_only": True,
            "recovery_authorized": False,
            "source_admitted": False,
            "provider_price_requests": 0,
            "drive_writes": 0,
            "broker_orders": 0,
        }, sort_keys=True))
        raise ValueError("P058_UNCOMMITTED_NATIVE_CHUNK_REQUIRES_REVIEW")
    if state.chunk_count != state.manifest_count:
        raise ValueError("P058_NATIVE_CHUNK_MANIFEST_COUNT_MISMATCH")

    manifest = state.last_manifest
    label = manifest["last_native_open_label"]
    zone = manifest["exchange_timezone"]
    if zone != "Australia/Sydney":
        raise ValueError("P058_UNEXPECTED_EURUSD_EXCHANGE_ZONE")
    # P0.71 aligns read-only lag reporting with the EXISTING P0.59/P0.64
    # writer publication guard. Never report a just-closed H4/D1 as due
    # before SOURCE_PUBLICATION_BUFFER has elapsed. This is an audit-only
    # change; vendor requests, schedules and Drive writes are untouched.
    publication_safe_utc = now_utc - SOURCE_PUBLICATION_BUFFER
    if interval == "4h":
        last = datetime.strptime(label,"%Y-%m-%d %H:%M:%S").replace(
            tzinfo=UTC)
        if last.hour % 4 or last.minute or last.second:
            raise ValueError("P058_NATIVE_H4_NOT_ON_UTC_GRID")
        current_open = publication_safe_utc.replace(
            hour=(publication_safe_utc.hour//4)*4,
            minute=0,second=0,microsecond=0)
        expected_last_closed = current_open-timedelta(hours=4)
        if last > expected_last_closed:
            raise ValueError("P058_FUTURE_OR_UNCLOSED_NATIVE_H4")
        lag = int((expected_last_closed-last)//timedelta(hours=4))
        lag_unit = "4h_closed_slots"
        expected_label = expected_last_closed.strftime("%Y-%m-%d %H:%M:%S")
    else:
        last_date = date.fromisoformat(label)
        today_local = publication_safe_utc.astimezone(
            ZoneInfo(zone)).date()
        expected_last_closed_day = today_local-timedelta(days=1)
        if last_date > expected_last_closed_day:
            raise ValueError("P058_FUTURE_OR_UNCLOSED_NATIVE_D1")
        # Sydney-local *calendar date* lag, NOT market-session SLO.
        lag = (expected_last_closed_day-last_date).days
        lag_unit = "calendar_days_not_market_sessions"
        expected_label = expected_last_closed_day.isoformat()
    if lag < 0:
        raise ValueError("P058_NEGATIVE_NATIVE_LAG")

    return {
        "status": ("LAST_EXPECTED_NATIVE_SLOT_PRESENT" if lag == 0
                   else "LAGGING_OR_MARKET_CLOSED_REVIEW_REQUIRED"),
        "symbol": SYMBOL, "interval": interval,
        "last_native_open_label": label,
        "exchange_timezone": zone,
        "time_reference": manifest["time_reference"],
        "lag": lag, "lag_unit": lag_unit,
        "latest_publication_eligible_label": expected_label,
        "publication_grace_seconds": int(
            SOURCE_PUBLICATION_BUFFER.total_seconds()),
        "publication_grace_aligned_to_writer": True,
        "manifest_count": state.manifest_count,
        "chunk_count": state.chunk_count,
        "historical_manifest_chunk_pairs_verified": state.manifest_count,
        "full_bounded_archive_verified": True,
        "uncommitted_chunks": 0,
        "total_closed_native_bars": manifest["total_closed_native_bars"],
        "last_manifest_sha256": digest(manifest),
        "source": "TWELVE_DATA_COMPOSITE_MID",
        "observed_only_not_market_session_sla": True,
        "read_only": True, "twelve_data_api_calls": 0,
        "drive_writes": 0, "broker_orders": 0,
        "numeric_buy_sell_signals": 0,
        **native_capacity_readonly_receipt(state),
    }


def main() -> None:
    # Existing owner-enabled gates; this job never uses writer credentials
    # or the vendor key. No independent native cron write is activated.
    if (os.environ.get("MFX_REAL_CACHE_ENABLED") != "true"
            or os.environ.get("MFX_V2_BATCH_CACHE_ACCEPTED") != "true"
            or os.environ.get("MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED") != "true"):
        print("MFX_A04_P58_NATIVE_AUDIT_DISABLED_THREE_WAY_GATE")
        return
    auth = _drive_auth_info()
    _require_oauth_cache_folders(auth)
    session = _session(auth)
    now = datetime.now(UTC)
    h4_blocked = False
    try:
        h4_receipt = audit_native_cache(
            PrivateNativeDriveStore(session,symbol=SYMBOL,interval="4h"),
            interval="4h",now_utc=now)
    except ValueError as exc:
        if str(exc) != "P058_UNCOMMITTED_NATIVE_CHUNK_REQUIRES_REVIEW":
            raise
        # Only this known isolated orphan permits further read-only D1
        # diagnostics; the combined gate remains failed.
        h4_blocked = True
        h4_receipt = {}
    receipts = [
        h4_receipt,
        audit_native_cache(
            PrivateNativeDriveStore(session,symbol=SYMBOL,interval="1day"),
            interval="1day",now_utc=now),
    ]
    quarantine = audit_d1_quarantine_readonly(
        PrivateD1QuarantineStore(session),
        canonical_d1_manifest_sha256=receipts[1]["last_manifest_sha256"],
        now_utc=now,
    )
    d1_fresh_epoch: dict[str,Any] = {
        "status":"P171_PENDING_NEW_PROVIDER_D1_REFETCH",
        "old_d1_immutable_archive_unchanged":True,
        "new_source_epoch_selected":False,
        "drive_writes":0,"vendor_calls":0,"broker_orders":0,
    }
    if os.environ.get("MFX_D1_OWNER_REBASE_20261111") == "true":
        fresh = audit_fresh_epoch(
            PrivateD1FreshEpochStore(session),
            origin_v1_sha=receipts[1]["last_manifest_sha256"])
        if fresh.orphan_chunk is not None:
            raise ValueError("P171_FRESH_EPOCH_UNCOMMITTED_ORPHAN")
        if fresh.last_manifest is not None:
            # Calendar-lag is an observational local-date comparison, NOT
            # a claim about a proven provider trading-session schedule.
            actual_day = date.fromisoformat(
                fresh.last_manifest["last_native_open_label"])
            eligible_day = (now-SOURCE_PUBLICATION_BUFFER).astimezone(
                ZoneInfo("Australia/Sydney")).date()-timedelta(days=1)
            if actual_day > eligible_day:
                raise ValueError("P173_FUTURE_OR_UNCLOSED_FRESH_D1_EPOCH")
            epoch_calendar_lag = (eligible_day-actual_day).days
            d1_fresh_epoch = {
                "status":"P171_NEW_D1_EPOCH_FULL_SHA_ACCEPTED",
                "active_d1_calendar_lag_not_market_sessions":epoch_calendar_lag,
                "latest_expected_closed_local_label":eligible_day.isoformat(),
                "manifest_count":fresh.manifests,
                "chunk_count":fresh.chunks,
                "total_closed_bars":fresh.last_manifest["total_closed_bars"],
                "last_native_open_label":
                    fresh.last_manifest["last_native_open_label"],
                "last_manifest_sha256":digest(fresh.last_manifest),
                "legacy_d1_v1_closed_bars_preserved":
                    receipts[1]["total_closed_native_bars"],
                "legacy_v1_sha_verified":True,
                "new_source_epoch_selected":True,
                "may_publish_buy_sell":False,
                "drive_writes":0,"vendor_calls":0,"broker_orders":0,
            }
            print("MFX_P171_D1_FRESH_EPOCH_READONLY_FULL_SHA_AUDIT_PASS")
    # P0.192: the owner-selected 18-Nov D1 epoch is fully disjoint from
    # the preserved P171 archive. Its absence before the first eligible
    # CLOSED Sydney 18-Nov bar is an expected NOT-YET-BOOTSTRAPPED state,
    # not a reason to claim a valid latest D1 source or use pre-cutoff rows.
    prior_p171_archive = d1_fresh_epoch
    p193_source_reader: dict[str, Any] = {
        "status": "P194_NOT_ENABLED_NO_PRODUCTION_SOURCE_CLAIM",
        "may_publish_buy_sell": False, "provider_price_requests": 0,
        "drive_writes": 0, "broker_orders": 0,
    }
    if os.environ.get("MFX_D1_OWNER_CUTOFF_20261118") == "true":
        nov18 = audit_nov18_epoch(
            PrivateD1Nov18Store(session),
            origin_v1_sha=receipts[1]["last_manifest_sha256"],
        )
        if nov18.orphan_chunk is not None:
            raise ValueError("P192_D1_20261118_UNCOMMITTED_ORPHAN")
        p193_source_reader = {
            "status": "P194_WAITING_FOR_FIRST_P192_CLOSED_D1",
            "may_publish_buy_sell": False, "provider_price_requests": 0,
            "drive_writes": 0, "broker_orders": 0,
        }
        d1_fresh_epoch = {
            "status":"P192_WAITING_FOR_FIRST_CLOSED_20261118_D1",
            "owner_cutoff_local_date":"2026-11-18",
            "no_pre_cutoff_rows_in_owner_epoch":True,
            "older_p171_archive_selected_for_new_d1":False,
            "publisher_first_known_verified":False,
            "source_licence_verified":False,
            "new_source_epoch_selected":False,
            "drive_writes":0,"vendor_calls":0,"broker_orders":0,
            "may_publish_buy_sell":False,
        }
        if nov18.last_manifest is not None:
            actual_day = date.fromisoformat(
                nov18.last_manifest["last_native_open_label"])
            eligible_day = (now-SOURCE_PUBLICATION_BUFFER).astimezone(
                ZoneInfo("Australia/Sydney")).date()-timedelta(days=1)
            if actual_day > eligible_day:
                raise ValueError("P192_FUTURE_OR_UNCLOSED_OWNER_D1_EPOCH")
            d1_fresh_epoch = {
                **d1_fresh_epoch,
                "status":"P192_D1_20261118_FULL_SHA_READONLY_ACCEPTED",
                "new_source_epoch_selected":True,
                "active_d1_calendar_lag_not_market_sessions":
                    (eligible_day-actual_day).days,
                "latest_expected_closed_local_label":eligible_day.isoformat(),
                "manifest_count":nov18.manifests,
                "chunk_count":nov18.chunks,
                "total_closed_bars":nov18.last_manifest["total_closed_bars"],
                "last_native_open_label":
                    nov18.last_manifest["last_native_open_label"],
                "last_manifest_sha256":digest(nov18.last_manifest),
            }
            print("MFX_P192_D1_OWNER_20261118_READONLY_FULL_SHA_PASS")
            # P0.194 independently EXECUTES the actual P193 consumer's
            # exact real-root SHA pin against the live GET-only Drive.
            # Independent of the P192 auditor above: SHA-complete source
            # chain and observed-at-decision plus Sydney close must agree.
            # No M5/P171 private prices used, no vendor request, no write.
            source = read_p192_owner_d1_epoch(
                PrivateD1Nov18Store(session),
                old_v1_manifest_sha256=receipts[1]["last_manifest_sha256"],
                asof_utc=now,
            )
            if (source.active_source_epoch != P193_SOURCE_VERSION
                    or source.legacy_v1_manifest_sha256 !=
                        receipts[1]["last_manifest_sha256"]
                    or source.epoch_manifest_sha256 !=
                        d1_fresh_epoch["last_manifest_sha256"]
                    or source.epoch_manifest_pairs_full_sha !=
                        d1_fresh_epoch["manifest_count"]
                    or source.verified_new_d1_candles !=
                        d1_fresh_epoch["total_closed_bars"]
                    or source.last_native_open_label !=
                        d1_fresh_epoch["last_native_open_label"]
                    or source.original_pre_cutoff_d1_rows_in_source != 0
                    or source.provider_price_requests != 0
                    or source.drive_writes != 0
                    or source.broker_orders != 0
                    or source.may_publish_buy_sell
                    or source.publisher_first_known_verified
                    or source.provider_account_rights_verified):
                raise ValueError("P194_ACTUAL_P193_SOURCE_ROOT_OR_AUTHORITY_DRIFT")
            p193_source_reader = {
                "status": "P194_REAL_P193_GET_ONLY_SOURCE_ROOT_ASOF_ACCEPTED",
                "active_source_epoch": P193_SOURCE_VERSION,
                "source_manifest_sha256": source.epoch_manifest_sha256,
                "source_manifest_pairs_sha_verified":
                    source.epoch_manifest_pairs_full_sha,
                "source_closed_d1_bars": source.verified_new_d1_candles,
                "first_permitted_source_day": "2026-11-18",
                "last_native_open_label": source.last_native_open_label,
                "pre_cutoff_prices_in_active_source": False,
                "publisher_first_known_verified": False,
                "provider_account_rights_verified": False,
                "may_publish_buy_sell": False,
                "provider_price_requests": 0,
                "drive_writes": 0, "broker_orders": 0,
                "read_only": True,
                "entire_six_tf_manual_workflow_executed_here": False,
            }
            print("MFX_P194_LIVE_P193_D1_READER_ROOT_ASOF_SHA_PASS")
    print("MFX_P170_D1_QUARANTINE_INDEPENDENT_READONLY_SHA_PASS")
    if h4_blocked:
        print("MFX_P335_D1_DIAGNOSTIC_H4_HELD " + json.dumps({
            "status": "H4_ORPHAN_D1_READONLY_DIAGNOSTIC_ONLY",
            "combined_audit_pass": False,
            "d1_legacy": receipts[1],
            "d1_quarantine_readonly": quarantine,
            "d1_fresh_epoch_readonly": d1_fresh_epoch,
            "p193_real_active_d1_source_reader": p193_source_reader,
            "source_admitted": False,
            "recovery_authorized": False,
            "provider_price_requests": 0, "drive_writes": 0,
            "broker_orders": 0, "may_publish_buy_sell": False,
        }, sort_keys=True))
        # Only a completed isolated-H4-hold D1 diagnostic emits this output.
        # The workflow still records the primary audit failure.
        if os.environ.get("GITHUB_ACTIONS") == "true":
            output_path = os.environ.get("GITHUB_OUTPUT")
            if output_path:
                with open(output_path, "a", encoding="utf-8") as output:
                    output.write("h4_orphan_d1_diagnostic=true\n")
        raise ValueError("P058_UNCOMMITTED_NATIVE_CHUNK_REQUIRES_REVIEW")
    print("MFX_A04_P58_NATIVE_H4_D1_READONLY_FULL_SHA_AUDIT_PASS")
    print(json.dumps({
        "status": (
            ("ACTIVE_H4_AND_REBASED_D1_EXPECTED_SLOTS_PRESENT"
             if (receipts[0]["lag"] == 0
                 and d1_fresh_epoch.get(
                     "active_d1_calendar_lag_not_market_sessions") == 0)
             else "ACTIVE_D1_REBASED_OR_H4_LAG_REVIEW_ONLY")
            if d1_fresh_epoch["new_source_epoch_selected"]
            else ("BOTH_LATEST_SLOTS_PRESENT"
                  if all(r["lag"] == 0 for r in receipts)
                  else "ONE_OR_MORE_INTERVALS_LAGGING_REVIEW_ONLY")),
        "results": receipts,
        "d1_quarantine_readonly": quarantine,
        "d1_fresh_epoch_readonly": d1_fresh_epoch,
        "p171_prior_d1_epoch_archived_readonly":(
            prior_p171_archive
            if os.environ.get("MFX_D1_OWNER_CUTOFF_20261118") == "true"
            else None),
        "p193_real_active_d1_source_reader": p193_source_reader,
        "provider_price_requests": 0,
        "drive_writes": 0,
        "read_only": True,
        # P0.64 already enabled a separate FOUR-way gated hourly source
        # writer. The P0.58 audit is read-only and does not attest it ran.
        "no_automated_native_writer": False,
        "this_job_writes_native_archive": False,
        "native_writer_schedule_evaluated_here": False,
        "broker_orders": 0,
        "approved_numeric_buy_sell_signals": False,
        "raw_ohlc_in_logs": False,
    },sort_keys=True))


if __name__ == "__main__":
    main()
