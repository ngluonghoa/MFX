"""Owner-gated MFX 1.0: manual GitHub Actions GET-only Drive six-TF evidence.

Never a scheduled writer, vendor price caller, execution interface, or market
signal. This is an integration *capability*, not proof a real run occurred.
"""
from __future__ import annotations

from dataclasses import replace
from datetime import datetime, timedelta, timezone
import json
import os
import re
from typing import Any
from urllib.parse import urlsplit

from mfx_research.six_tf_sealed_archive_consumer import (
    ReadOnlyObjectStore, SealedArchiveSixTFReceipt,
    D1_HOLD_PUBLIC_STATUS, D1_KNOWN_SOURCE_REVISION_INCIDENT,
    consume_sealed_archives_for_six_tf,
)
from mfx_research.hourly_source_freshness import diagnose_hourly_m5_freshness
from mfx_research.unified_modes import MfxMode
from mfx_research.signal_only_six_tf_response import (
    build_signal_only_research_response,
    CalibrationDisposition, ReleaseEvidenceScope, unqualified_release_output,
)
from mfx_research.ohlc_first_optional_bidask_policy import (
    classify_ohlc_first_mode,
)
from mfx_research.six_tf_private_candle_geometry import (
    compute_private_six_tf_candle_geometry,
)
from mfx_research.sealed_multibar_private_features import (
    PrivateMultiBarReceipt, VERSION as MULTIBAR_VERSION,
)
from mfx_research.sealed_private_pivot_sensitivity import (
    PrivatePivotSensitivityReceipt, VERSION as PRIVATE_PIVOT_VERSION,
    POLICY_WINDOWS,
)
from mfx_research.b2_s2_source_computation_crosswalk import (
    reconcile_b2s2_source_to_computation,
)
from mfx_research.sealed_private_m15_microbreak import (
    PrivateMicroBreakReceipt, compute_private_sealed_m15_microbreak,
)
from mfx_research.p035_owner_proposal_intake import _same_typed_receipt
from mfx_research.p177_real_source_b2s2_readiness import (
    PrivateB2S2Readiness, compute_private_option_b2s2_requirements,
)
from mfx_research.p178_b2s2_36_owner_review_queue import (
    compile_source_owner_36_review_queue,
)
from tools.run_a04_p45_cloud_twelve_data_cache import (
    CHUNK_FOLDER, MANIFEST_FOLDER, _drive_auth_info,
    _require_oauth_cache_folders, _session,
)
from tools.run_a04_p46_cloud_batch_cache import PrivateDriveBatchStore
from tools.mfx_native_htf_drive_seal import PrivateNativeDriveStore
from mfx_cache.native_d1_fresh_epoch import (
    PREFIX as ARCHIVED_P171_D1_PREFIX,
)
from mfx_cache.native_d1_epoch_20261118 import (
    PREFIX as ACTIVE_D1_PREFIX, PrivateD1FreshEpochStore as PrivateD1Nov18Store,
)

from mfx_cache.p209_d1_revision_snapshot_cache import (
    PREFIX as REVISED_D1_PREFIX, PrivateP209D1Store,
)

from tools.mfx_private_observed_replay_drive import (
    capture_replay_metadata, observed_replay_in_existing_probe,
)
from mfx_cache.td_m5_codec import canonical

VERSION = "MFX_V1_MANUAL_PRIVATE_DRIVE_GET_ONLY_SIX_TF_V1"
CONFIRMATION = "READ_ONLY_NO_SIGNAL"
READ_APPROVAL = "MFX_V1_SIX_TF_MANUAL_READONLY_APPROVED"
EXISTING_GATES = (
    "MFX_REAL_CACHE_ENABLED", "MFX_V2_BATCH_CACHE_ACCEPTED",
    "MFX_NATIVE_HTF_DRIVE_WRITE_ACCEPTED",
)
ALLOWED_PREFIXES = (
    "MFX_TD_EURUSD_M5_V2_", "MFX_TD_EURUSD_H4_NATIVE_V1_",
    "MFX_TD_EURUSD_D1_NATIVE_V1_",
    ARCHIVED_P171_D1_PREFIX, ACTIVE_D1_PREFIX, REVISED_D1_PREFIX,
)
DRIVE_API = "https://www.googleapis.com"
ID_RE = re.compile(r"^[A-Za-z0-9_-]{8,160}$")
MAX_DRIVE_GETS = 8000


class GetOnlyDriveSession:
    """Narrow proxy: no POST/PATCH/PUT/DELETE/request, no vendor host."""

    __slots__ = ("__session", "get_count")

    def __init__(self, session: Any) -> None:
        if session is None or not callable(getattr(session, "get", None)):
            raise ValueError("MFX_V1_READONLY_INVALID_GET_SESSION")
        self.__session = session
        self.get_count = 0

    def get(self, url: str, *, params: dict[str, Any],
            timeout: int) -> Any:
        if (type(url) is not str or type(params) is not dict
                or type(timeout) is not int or not 1 <= timeout <= 60):
            raise ValueError("MFX_V1_READONLY_GET_ARGUMENTS_DENIED")
        u = urlsplit(url)
        if (u.scheme != "https" or u.netloc != "www.googleapis.com"
                or u.username is not None or u.password is not None
                or u.query or u.fragment):
            raise ValueError("MFX_V1_READONLY_GOOGLE_DRIVE_HOST_REQUIRED")
        if u.path == "/drive/v3/files":
            q = params.get("q")
            if (type(q) is not str
                    or not any(q.startswith(
                        f"'{folder}' in parents and name contains '"
                        ) for folder in (CHUNK_FOLDER, MANIFEST_FOLDER))
                    or not any(f"name contains '{prefix}" in q
                               for prefix in ALLOWED_PREFIXES)
                    or not q.endswith("and trashed = false")
                    or params.get("supportsAllDrives") != "true"
                    or params.get("includeItemsFromAllDrives") != "true"):
                raise ValueError("MFX_V1_READONLY_DRIVE_LIST_SCOPE_DENIED")
            allowed_keys = {
                "q", "pageSize", "fields", "supportsAllDrives",
                "includeItemsFromAllDrives", "pageToken",
            }
            if set(params) - allowed_keys:
                raise ValueError("MFX_V1_READONLY_LIST_EXTRA_ARGUMENT_DENIED")
        elif u.path.startswith("/drive/v3/files/"):
            file_id = u.path.rsplit("/", 1)[-1]
            if (ID_RE.fullmatch(file_id) is None
                    or params != {
                        "alt": "media", "supportsAllDrives": "true",
                    }):
                raise ValueError("MFX_V1_READONLY_FILE_SCOPE_DENIED")
        else:
            raise ValueError("MFX_V1_READONLY_NON_DRIVE_API_DENIED")

        if self.get_count >= MAX_DRIVE_GETS:
            raise ValueError("MFX_V1_READONLY_GET_REQUEST_LIMIT")
        self.get_count += 1
        return self.__session.get(url, params=params, timeout=timeout)


class ReadOnlyView:
    """Only list/read is reachable by the signal research consumer."""

    __slots__ = ("__store", "__capture", "__frozen", "__records", "__bytes",
                 "__replay_reads")

    def __init__(self, store: Any, *, capture: bool = False) -> None:
        if (not callable(getattr(store, "list_names", None))
                or not callable(getattr(store, "read", None))):
            raise ValueError("MFX_V1_READONLY_STORE_CONTRACT_REQUIRED")
        self.__store = store
        if type(capture) is not bool:
            raise ValueError("P224_CAPTURE_FLAG_REQUIRED")
        self.__capture = capture
        self.__frozen = False
        self.__records: dict[tuple[str, str], bytes] = {}
        self.__bytes = 0
        self.__replay_reads = 0

    def freeze_for_replay(self) -> None:
        if not self.__capture or self.__frozen:
            raise ValueError("P224_INVALID_CAPTURE_PHASE")
        self.__frozen = True

    @property
    def replay_reads(self) -> int:
        return self.__replay_reads

    def list_names(self, bucket: str) -> tuple[str, ...]:
        return self.__store.list_names(bucket)

    def read(self, bucket: str, name: str) -> dict[str, Any]:
        key = (bucket, name)
        if self.__frozen:
            if key not in self.__records:
                raise ValueError("P224_UNAUDITED_REPLAY_OBJECT")
            self.__replay_reads += 1
            return json.loads(self.__records[key])
        result = self.__store.read(bucket, name)
        if self.__capture:
            if type(result) is not dict:
                raise ValueError("P224_TYPED_CAPTURE_REQUIRED")
            body = canonical(result)
            prior = self.__records.get(key)
            if prior is not None and prior != body:
                raise ValueError("P224_REPEATED_LIVE_READ_DRIFT")
            if prior is None:
                if (len(self.__records) >= MAX_DRIVE_GETS
                        or self.__bytes + len(body) > 64 * 1024 * 1024):
                    raise ValueError("P224_BOUNDED_CAPTURE_LIMIT")
                self.__records[key] = body
                self.__bytes += len(body)
        return result


def manual_dispatch_authorized(settings: dict[str, str]) -> bool:
    """Separate new owner flag; never inferred from legacy cache writers."""
    if type(settings) is not dict:
        return False
    return (settings.get(READ_APPROVAL) == "true"
            and settings.get("MFX_V1_READONLY_CONFIRMATION") == CONFIRMATION
            and all(settings.get(name) == "true" for name in EXISTING_GATES))


def private_get_only_probe(
    upstream_session: Any, *, asof_utc: datetime,
) -> tuple[SealedArchiveSixTFReceipt, int]:
    """Actual Drive access is supplied by GitHub OAuth, NEVER by this API.

    Fixed original source-reviewed M5 root/checkpoint pins are mandatory;
    synthetic fixture pin overrides are intentionally not an argument.
    """
    session = GetOnlyDriveSession(upstream_session)
    m5 = ReadOnlyView(PrivateDriveBatchStore(session), capture=True)
    h4 = ReadOnlyView(
        PrivateNativeDriveStore(session, symbol="EUR/USD", interval="4h"), capture=True)
    d1: ReadOnlyObjectStore = ReadOnlyView(
        PrivateNativeDriveStore(session, symbol="EUR/USD", interval="1day"))
    # P0.193: the owner selected a fresh 18-Nov Sydney-local D1 root
    # that is independently SHA pinned to a real source audit. The original
    # V1 and P171 archives remain read-only historical evidence, NEVER
    # input candles for the active research D1 after that cutoff.
    active_d1 = ReadOnlyView(PrivateD1Nov18Store(session), capture=True)
    revised = ReadOnlyView(PrivateP209D1Store(session), capture=True)
    metadata = capture_replay_metadata(session)
    evidence = consume_sealed_archives_for_six_tf(
        m5, h4, d1, asof_utc=asof_utc,
        owner_nov18_d1_epoch_store=active_d1,
        revised_d1_research_store=revised)
    first_audit_gets = session.get_count
    for view in (m5, h4, active_d1, revised):
        view.freeze_for_replay()
    observed = observed_replay_in_existing_probe(
        session, evidence, m5, h4, active_d1, revised,
        asof_utc=asof_utc, metadata_before_audit=metadata)
    observed = replace(observed, replay_io_counts=(
        first_audit_gets, session.get_count-first_audit_gets,
        sum(view.replay_reads for view in (m5, h4, active_d1, revised))))
    return replace(evidence, private_observed_replay=observed), session.get_count


def _safe_microbreak_public_history(status: str) -> str:
    """Never expose whether a private pivot or crossing was actually seen.

    Only input history sufficiency may cross into public GitHub logs; both
    'there is a known pivot' and 'there is no pivot' yield identical text.
    """
    if type(status) is not str:
        raise ValueError("MFX_V1_PRIVATE_M15_STATUS_TYPE_DENIED")
    if status in (
        "PRIVATE_PRIOR_CONFIRMED_M15_LEVEL_EVALUATED",
        "NO_PRIOR_RIGHT_CLOSED_M15_PIVOT",
    ):
        return "M15_CLOSED_HISTORY_ONLY_PRIVATE_EVENT_REDACTED"
    if status in (
        "M15_MISSING_OR_STALE",
        "INSUFFICIENT_CLOSED_M15_HISTORY",
    ):
        return status
    raise ValueError("MFX_V1_PRIVATE_M15_UNKNOWN_STATUS_DENIED")


def safe_summary(
    evidence: SealedArchiveSixTFReceipt, *, drive_gets: int,
) -> dict[str, Any]:
    """Only SHA/count/time/status metadata, NEVER raw OHLC/keys/Drive IDs."""
    if (type(evidence) is not SealedArchiveSixTFReceipt
            or type(drive_gets) is not int or not 0 <= drive_gets <= MAX_DRIVE_GETS
            or evidence.technical.action != "NO_SIGNAL"
            or evidence.technical.stage != "UNVERIFIED"
            or evidence.may_publish_buy_sell or evidence.may_trade
            or not evidence.github_reviewed_m5_anchors_checked):
        raise ValueError("MFX_V1_READONLY_UNSAFE_OR_UNVERIFIED_RECEIPT")
    full = (
        evidence.m5_sha_audit_mode == "FULL_BOUNDED_ALL_RAW_SHA"
        and evidence.all_three_bounded_sha_chains_verified
        and evidence.m5_full_historical_raw_sha_verified
        and evidence.m5_historical_raw_chunks_not_reread == 0
        and evidence.m5_total_archived_manifest_pairs ==
            evidence.m5_manifest_pairs_full_sha
        and evidence.m5_total_manifest_parent_chain_verified ==
            evidence.m5_total_archived_manifest_pairs
        and evidence.m5_recent_raw_sha_verified
    )
    rolling = (
        evidence.m5_sha_audit_mode ==
            "ROOT_PINNED_ALL_MANIFESTS_LATEST_256_CHUNKS"
        and not evidence.all_three_bounded_sha_chains_verified
        and not evidence.m5_full_historical_raw_sha_verified
        and evidence.m5_recent_raw_sha_verified
        and evidence.m5_manifest_pairs_full_sha == 256
        and evidence.m5_historical_raw_chunks_not_reread > 0
        and evidence.m5_total_manifest_parent_chain_verified ==
            evidence.m5_total_archived_manifest_pairs
        and evidence.m5_total_archived_manifest_pairs ==
            evidence.m5_historical_raw_chunks_not_reread + 256
    )
    if not (full or rolling):
        raise ValueError("MFX_V1_READONLY_UNSAFE_SHA_SCOPE_NOT_ESTABLISHED")
    technical = evidence.technical
    freshness = diagnose_hourly_m5_freshness(
        m5_latest_hour_utc=evidence.m5_latest_source_hour_utc,
        asof_utc=datetime.fromisoformat(technical.asof_utc),
    )
    if ((freshness["closed_source_slot_gaps"]["M5"] == 0)
            != ("M5" not in technical.missing_or_stale_frames)
            or (freshness["closed_source_slot_gaps"]["M15"] == 0)
            != ("M15" not in technical.missing_or_stale_frames)):
        raise ValueError("MFX_V1_READONLY_SOURCE_FRESHNESS_RECEIPT_DRIFT")
    # P0.176: expose only counts and SHA of the source provenance seam, never
    # source OHLC. A fake fresh-epoch receipt without a proven old prefix is
    # not allowed to produce an apparently healthy technical report.
    if evidence.active_d1_source_epoch == "P171_D1_FRESH_20261111":
        sha = evidence.active_d1_composed_history_sha256
        if (type(sha) is not str or len(sha) != 64
                or any(c not in "0123456789abcdef" for c in sha)
                or evidence.original_preincident_d1_rows_verified < 1
                or evidence.new_epoch_d1_rows_in_context < 1
                or not evidence.archived_v1_d1_manifest_tip_sha256):
            raise ValueError("P176_SOURCE_SEAM_SHA_OR_COUNTS_MISSING")
    if evidence.active_d1_source_epoch == "P192_D1_FRESH_20261118":
        if (evidence.active_d1_composed_history_sha256 != ""
                or evidence.original_preincident_d1_rows_verified != 0
                or evidence.new_epoch_d1_rows_in_context < 1
                or evidence.archived_v1_d1_manifest_tip_sha256 == ""
                or evidence.d1_manifest_tip_sha256 ==
                    evidence.archived_v1_d1_manifest_tip_sha256):
            raise ValueError("P193_D1_OWNER_NOV18_NO_PRE_CUTOFF_SOURCE_REQUIRED")
    # P0.149 presentation is now consumed by the ACTUAL existing optional
    # GitHub OAuth GET-only adapter, without making another Drive/vendor call.
    signal_only = build_signal_only_research_response(evidence)
    release_gate = unqualified_release_output(
        mode=MfxMode.RESEARCH, scope=ReleaseEvidenceScope.CURRENT_SIX_TF,
        calibration=CalibrationDisposition.NOT_EVALUATED)
    if (signal_only.action != "NO_SIGNAL"
            or signal_only.stage != "UNVERIFIED"
            or signal_only.quote_side != "MID"
            or signal_only.asof_utc != technical.asof_utc
            or signal_only.frames_present != tuple(
                f.frame for f in technical.frames)
            or signal_only.frames_missing_or_stale !=
                technical.missing_or_stale_frames
            or signal_only.may_publish_buy_sell or signal_only.may_trade):
        raise ValueError("MFX_V1_READONLY_SIGNAL_PRESENTATION_DRIFT")
    # P0.163: REAL D1 source is on persistent owner HOLD (#147).
    # P0.162 intentionally returns NONE for all private computations.
    # Present only previously SHA-audited custody metadata plus NO_SIGNAL:
    # never run geometry, private pivots, 36-rule crosswalk or risk research.
    if evidence.status == D1_HOLD_PUBLIC_STATUS:
        if (signal_only.technical_status !=
                "SIX_TF_SOURCE_QUARANTINED_NO_SIGNAL"
                or D1_HOLD_PUBLIC_STATUS not in signal_only.reason_codes
                or evidence.native_d1_numeric_revision_quarantine_incident !=
                    D1_KNOWN_SOURCE_REVISION_INCIDENT):
            raise ValueError("MFX_V1_D1_SOURCE_HOLD_PROJECTION_DRIFT")
        return {
            "schema": VERSION,
            "status": D1_HOLD_PUBLIC_STATUS,
            "action": "NO_SIGNAL",
            "stage": "UNVERIFIED",
            "asof_utc": technical.asof_utc,
            "sha_verified_source_freshness_timing": freshness,
            "frames_present": [f.frame for f in technical.frames],
            "frames_missing_or_stale": list(
                technical.missing_or_stale_frames),
            "technical_six_frame_ready":
                technical.research_technical_context_complete,
            "source_authoritative_for_signals": False,
            "m5_manifest_chunk_pairs_full_sha":
                evidence.m5_manifest_pairs_full_sha,
            "m5_sha_audit_mode": evidence.m5_sha_audit_mode,
            "m5_full_historical_raw_sha_verified":
                evidence.m5_full_historical_raw_sha_verified,
            "m5_total_manifest_parent_chain_verified":
                evidence.m5_total_manifest_parent_chain_verified,
            "m5_total_archived_manifest_pairs":
                evidence.m5_total_archived_manifest_pairs,
            "m5_historical_raw_chunks_not_reread":
                evidence.m5_historical_raw_chunks_not_reread,
            "h4_manifest_chunk_pairs_full_sha":
                evidence.h4_manifest_pairs_full_sha,
            "d1_manifest_chunk_pairs_full_sha":
                evidence.d1_manifest_pairs_full_sha,
            "m5_tip_sha256": evidence.m5_manifest_tip_sha256,
            "h4_tip_sha256": evidence.h4_manifest_tip_sha256,
            "d1_tip_sha256": evidence.d1_manifest_tip_sha256,
            "reviewed_m5_source_pins_matched": True,
            "native_d1_numeric_revision_quarantine_active": True,
            "native_d1_numeric_revision_quarantine_incident":
                D1_KNOWN_SOURCE_REVISION_INCIDENT,
            "private_signal_research_suppressed_by_d1_hold": True,
            "source_account_license_verified": False,
            "source_first_known_verified": False,
            "independent_external_witness_verified": False,
            "numeric_buy_sell_rules_approved": False,
            "bid_ask_cost_sl_tp_net_rr_approved": False,
            "historical_replay_oos_proven": False,
            "may_publish_buy_sell": False,
            "provider_price_requests": 0,
            "drive_reads": drive_gets,
            "drive_writes": 0,
            "broker_orders": 0,
            "raw_price_logged": False,
            "b2_s2_source_computation_crosswalk": {
                "status": "NOT_RUN_D1_SOURCE_QUARANTINE",
                "original_numeric_approvals": 0,
                "remaining_numeric_owner_decisions": 36,
                "rows": [],
            },
            "private_m15_microbreak": {
                "status": "NOT_RUN_D1_SOURCE_QUARANTINE",
            },
            "private_pivot_sensitivity": {
                "status": "NOT_RUN_D1_SOURCE_QUARANTINE",
            },
            "private_multibar_research": {
                "status": "NOT_RUN_D1_SOURCE_QUARANTINE",
            },
            "private_ohlc_geometry": {
                "status": "NOT_RUN_D1_SOURCE_QUARANTINE",
            },
            "analysis_mode_decision": {
                "status": "NOT_RUN_D1_SOURCE_QUARANTINE",
                "requires_mt4_or_mt5_terminal": False,
                "requires_bidask_for_executable_net_rr": True,
                "publishable_buy_sell": False,
                "broker_order_integration": False,
            },
            "signal_only_output": {
                "release_gate": release_gate,
                "schema_version": signal_only.schema_version,
                "action": signal_only.action,
                "stage": signal_only.stage,
                "technical_status": signal_only.technical_status,
                "quote_side": signal_only.quote_side,
                "frames_present": list(signal_only.frames_present),
                "frames_missing_or_stale": list(
                    signal_only.frames_missing_or_stale),
                "reason_codes": list(signal_only.reason_codes),
                "evidence_fingerprint_sha256":
                    signal_only.evidence_fingerprint_sha256,
                "zone_label": None,
                "entry_price": None,
                "stop_loss": None,
                "take_profit": None,
                "net_risk_reward": None,
                "publisher_first_known_utc": None,
                "source_numeric_rules_approved": False,
                "source_account_license_verified": False,
                "bid_ask_economics_approved": False,
                "historical_oos_approved": False,
                "may_publish_buy_sell": False,
                "may_trade": False,
            },
        }

    # Explicit owner-selected architecture: MID OHLC research does not need
    # a terminal or BID/ASK; live net-R:R does need separate licensed API data.
    # No additional Drive GET or quote request: classify the existing view.
    source_mode = classify_ohlc_first_mode(signal_only)
    # P0.154: the first REAL technical arithmetic over all PRESENT, sealed,
    # closed MID OHLC candles. Shapes remain private and in memory; do not
    # stringify prices, derived candle directions, body or wick calculations.
    private_geometry = compute_private_six_tf_candle_geometry(evidence)
    if (private_geometry.action != "NO_SIGNAL"
            or private_geometry.stage != "UNVERIFIED"
            or private_geometry.source_price_side != "MID"
            or private_geometry.may_publish_prices_or_derived_signals
            or private_geometry.may_trade
            or private_geometry.provider_requests
            or private_geometry.drive_price_cache_writes
            or private_geometry.broker_orders
            or len(private_geometry.shapes) != len(technical.frames)
            or private_geometry.frames_missing_or_stale !=
                technical.missing_or_stale_frames
            or private_geometry.source_fingerprint_sha256 !=
                signal_only.evidence_fingerprint_sha256):
        raise ValueError("MFX_V1_READONLY_PRIVATE_GEOMETRY_SOURCE_DRIFT")
    # P0.155: this is REAL history-based arithmetic computed *inside* the
    # existing source consumer from exactly the SAME SHA-validated buffers,
    # not an additional Drive read. Never log returns, TRs, derived highs,
    # lows, close direction, or the private input fingerprint.
    multibar = evidence.private_multibar
    if (type(multibar) is not PrivateMultiBarReceipt
            or multibar.version != MULTIBAR_VERSION
            or multibar.asof_utc != technical.asof_utc
            or multibar.action != "NO_SIGNAL"
            or multibar.stage != "UNVERIFIED"
            or multibar.source_price_side != "MID"
            or multibar.may_publish_prices_or_signals
            or multibar.may_trade or multibar.vendor_source_license_verified
            or multibar.first_known_publisher_verified
            or multibar.original_forex_numeric_source_approved
            or multibar.historical_asof_replay_proven
            or multibar.bidask_net_rr_available
            or multibar.confirmed_pivot_or_original_trend_inferred
            or multibar.provider_requests
            or multibar.drive_market_cache_writes
            or multibar.broker_orders
            or tuple(f.frame for f in multibar.frames) !=
                tuple(f.frame for f in technical.frames)
            or multibar.frames_missing_or_stale !=
                technical.missing_or_stale_frames
            or multibar.public_technical_context_complete !=
                technical.research_technical_context_complete):
        raise ValueError("MFX_V1_READONLY_MULTIBAR_PRIVATE_SCOPE_DRIFT")
    if any(
            (feature.observed_closed_candles < 1
             or feature.original_numeric_entry_source_approved
             or feature.data_rights_independently_verified
             or feature.provider_first_known_proven
             or feature.publishable_buy_sell
             or feature.latest_source_sha256_claim !=
                raw.evidence_sha256
             or feature.latest_source_label != raw.source_label)
            for feature, raw in zip(multibar.frames, technical.frames)):
        raise ValueError("MFX_V1_READONLY_MULTIBAR_SOURCE_DRIFT")
    # P0.156: strict right-candle closure research on the SAME source
    # buffers; no new Drive GET or price logs. These two exploratory pivot
    # window policies must NEVER become source-owner approved thresholds.
    pivot = evidence.private_pivot_sensitivity
    if (type(pivot) is not PrivatePivotSensitivityReceipt
            or pivot.version != PRIVATE_PIVOT_VERSION
            or pivot.asof_utc != technical.asof_utc
            or pivot.action != "NO_SIGNAL" or pivot.stage != "UNVERIFIED"
            or pivot.source_private_multibar_digest_sha256 !=
                multibar.private_input_digest_sha256
            or pivot.frames_missing_or_stale !=
                technical.missing_or_stale_frames
            or pivot.source_price_side != "MID"
            or pivot.original_forex_numeric_pivot_policy_approved
            or pivot.real_historical_first_known_verified
            or pivot.data_license_and_redistribution_verified
            or pivot.chronological_oos_acceptance
            or pivot.real_d1_session_continuity_qualified
            or pivot.net_bidask_rr_available
            or pivot.may_publish_price_derived_values_or_signals
            or pivot.may_trade or pivot.provider_requests
            or pivot.drive_cache_writes or pivot.broker_orders
            or len(pivot.studied) != len(POLICY_WINDOWS)*len(technical.frames)):
        raise ValueError("MFX_V1_READONLY_PIVOT_SENSITIVITY_AUTHORITY_DRIFT")
    for index, (left,right) in enumerate(POLICY_WINDOWS):
        batch=pivot.studied[
            index*len(technical.frames):(index+1)*len(technical.frames)]
        if (tuple(r.frame for r in batch) !=
                tuple(r.frame for r in technical.frames)
                or any(r.left_bars != left or r.right_bars != right
                       or r.source_price_side != "MID"
                       or r.real_data_rights_verified
                       or r.source_numeric_policy_verified
                       or r.may_publish_buy_sell
                       or any(p.independently_proven_first_known
                              or p.source_owner_numeric_rule_approved
                              or p.may_publish_buy_sell
                              for p in r.pivots)
                       or (r.frame == "D1" and
                           (r.status !=
                            "D1_SOURCE_SESSION_CALENDAR_UNVERIFIED"
                            or r.pivots))
                       for r in batch)):
            raise ValueError("MFX_V1_READONLY_PIVOT_SOURCE_POLICY_DRIFT")
    # P0.157: reconcile the EXACT 36 pinned B2/S2 owner obligations
    # against current private technical capability, NOT the source approval.
    # This re-checks local Git blob pins, not extra vendor/Drive GETs.
    source_crosswalk = reconcile_b2s2_source_to_computation(evidence)
    if (len(source_crosswalk.rows) != 36
            or source_crosswalk.original_b2s2_numeric_approvals
            or source_crosswalk.original_source_numeric_decisions_pending != 36
            or source_crosswalk.independently_authenticated_source_owner_formula
            or source_crosswalk.authorized_real_bidask_net_rr
            or source_crosswalk.original_forex_parity_proven
            or source_crosswalk.historical_oos_qualified
            or source_crosswalk.live_signal_release_approved
            or source_crosswalk.action != "NO_SIGNAL"
            or source_crosswalk.stage != "UNVERIFIED"
            or source_crosswalk.may_trade
            or source_crosswalk.provider_calls
            or source_crosswalk.drive_market_cache_writes
            or source_crosswalk.broker_orders):
        raise ValueError("MFX_V1_READONLY_SOURCE_COMPUTATION_36_NO_GO_DRIFT")
    # P0.158: independent re-check of the same private in-memory M15
    # computation. Never leak computed crossing direction or MID level.
    microbreak = evidence.private_m15_microbreak
    if (type(microbreak) is not PrivateMicroBreakReceipt
            or microbreak != compute_private_sealed_m15_microbreak(
                evidence.private_multibar, technical,
                evidence.private_pivot_sensitivity,
            )
            or microbreak.action != "NO_SIGNAL"
            or microbreak.stage != "UNVERIFIED"
            or microbreak.may_publish_prices_or_signals
            or microbreak.may_trade
            or microbreak.provider_requests
            or microbreak.drive_gets_added
            or microbreak.drive_writes
            or microbreak.broker_orders):
        raise ValueError("MFX_V1_READONLY_PRIVATE_M15_MICROBREAK_DRIFT")
    if (source_mode.publishable_buy_sell
            or source_mode.broker_order_integration
            or source_mode.requires_mt4_or_mt5_terminal
            or source_mode.bidask_quote_observed_and_licensed
            or source_mode.source_data_account_rights_verified):
        raise ValueError("MFX_V1_READONLY_OHLC_MODE_AUTHORITY_DRIFT")

    # P0.177: strict source re-check before showing only constant/aggregate
    # no-signal requirement-gap metadata. NEVER publish private price-derived
    # directional crosses, candidate pivot prices, or exact market levels.
    b2s2=evidence.private_b2s2_source_readiness
    if (type(b2s2) is not PrivateB2S2Readiness
            or not _same_typed_receipt(
                b2s2, compute_private_option_b2s2_requirements(
                    multibar, technical,evidence.private_pivot_sensitivity,
                    microbreak,
                    active_d1_source_epoch=evidence.active_d1_source_epoch))
            or b2s2.public_action!="NO_SIGNAL" or b2s2.stage!="UNVERIFIED"
            or b2s2.numeric_policy_approved or b2s2.may_trade
            or b2s2.may_publish_buy_sell
            or b2s2.market_price_requests or b2s2.drive_gets_added
            or b2s2.drive_writes or b2s2.broker_orders):
        raise ValueError("P177_PRIVATE_B2S2_REDACTED_GATE_DRIFT")
    safe_b2s2=b2s2.as_safe_summary()
    # P0.178: link ALL original 36 source paragraphs/phase requirements
    # to the private B2/S2 readiness receipt. Every original numeric rule
    # is still pending external owner approval. Public log is constant
    # source metadata and aggregate counts, NOT price-derived conditions.
    owner_queue=compile_source_owner_36_review_queue(
        source_crosswalk,b2s2,
        same_private_source_sha256=multibar.private_input_digest_sha256,
    )
    if (owner_queue.may_publish_buy_sell or owner_queue.may_trade
            or owner_queue.owner_evidence_authenticated
            or owner_queue.remaining_owner_decisions != 36
            or owner_queue.source_numeric_approvals != 0
            or owner_queue.provider_requests or owner_queue.drive_reads_added
            or owner_queue.drive_writes or owner_queue.broker_orders):
        raise ValueError("P178_ORIGINAL_OWNER_36_SOURCE_AUTHORITY_DRIFT")
    safe_owner_review=owner_queue.as_safe_summary()
    return {
        "schema": VERSION,
        "status": "MANUAL_AUTHENTICATED_DRIVE_GET_SOURCE_RESEARCH_ONLY",
        "action": "NO_SIGNAL",
        "stage": "UNVERIFIED",
        "asof_utc": technical.asof_utc,
        "sha_verified_source_freshness_timing": freshness,
        "frames_present": [f.frame for f in technical.frames],
        "frames_missing_or_stale": list(technical.missing_or_stale_frames),
        "technical_six_frame_ready": technical.research_technical_context_complete,
        "m5_manifest_chunk_pairs_full_sha": evidence.m5_manifest_pairs_full_sha,
        "m5_sha_audit_mode": evidence.m5_sha_audit_mode,
        "m5_full_historical_raw_sha_verified":
            evidence.m5_full_historical_raw_sha_verified,
        "m5_total_manifest_parent_chain_verified":
            evidence.m5_total_manifest_parent_chain_verified,
        "m5_total_archived_manifest_pairs":
            evidence.m5_total_archived_manifest_pairs,
        "m5_historical_raw_chunks_not_reread":
            evidence.m5_historical_raw_chunks_not_reread,
        "h4_manifest_chunk_pairs_full_sha": evidence.h4_manifest_pairs_full_sha,
        "d1_manifest_chunk_pairs_full_sha": evidence.d1_manifest_pairs_full_sha,
        "m5_tip_sha256": evidence.m5_manifest_tip_sha256,
        "h4_tip_sha256": evidence.h4_manifest_tip_sha256,
        "d1_tip_sha256": evidence.d1_manifest_tip_sha256,
        "active_d1_source_epoch": evidence.active_d1_source_epoch,
        "archived_original_d1_v1_tip_sha256":
            evidence.archived_v1_d1_manifest_tip_sha256,
        "active_d1_composed_history_sha256":
            evidence.active_d1_composed_history_sha256,
        "original_preincident_d1_rows_verified":
            evidence.original_preincident_d1_rows_verified,
        "new_epoch_d1_rows_in_context":
            evidence.new_epoch_d1_rows_in_context,
        "reviewed_m5_source_pins_matched": True,
        "source_account_license_verified": False,
        "source_first_known_verified": False,
        "independent_external_witness_verified": False,
        "numeric_buy_sell_rules_approved": False,
        "bid_ask_cost_sl_tp_net_rr_approved": False,
        "historical_replay_oos_proven": False,
        "may_publish_buy_sell": False,
        "provider_price_requests": 0,
        "drive_reads": drive_gets,
        "drive_writes": 0,
        "broker_orders": 0,
        "raw_price_logged": False,
        "b2_s2_private_source_readiness": safe_b2s2,
        "b2_s2_original_source_owner_review": safe_owner_review,
        "b2_s2_source_computation_crosswalk": {
            "status": "36_PINNED_OWNER_DECISIONS_PENDING_RESEARCH_ONLY",
            "source_locked_doc_id": source_crosswalk.source_locked_doc_id,
            "original_numeric_approvals":
                source_crosswalk.original_b2s2_numeric_approvals,
            "remaining_numeric_owner_decisions":
                source_crosswalk.original_source_numeric_decisions_pending,
            "original_forex_1to1_parity_proven": False,
            "licensed_real_bidask_net_rr": False,
            "first_known_verified": False,
            "historical_oos_approved": False,
            "public_signal_action": "NO_SIGNAL",
            "rows": [
                {
                    "rule_id": row.rule_id,
                    "requirement_id": row.source_requirement_id,
                    "phase": row.phase,
                    "original_source_paragraph_index":
                        row.original_source_paragraph_index,
                    "private_computation_state":
                        row.observed_research_state,
                    "original_numeric_owner_approved": False,
                } for row in source_crosswalk.rows
            ],
            "published_ohlc_or_private_pivot_price": False,
            "provider_requests_added": 0,
            "drive_gets_added": 0,
            "drive_writes": 0,
            "broker_orders": 0,
        },
        "private_m15_microbreak": {
            "status": "PRIVATE_CLOSED_M15_PREKNOWN_PIVOT_RESEARCH_ONLY",
            "profile_history_availability": [
                _safe_microbreak_public_history(x.status)
                for x in microbreak.profiles
            ],
            "profiles": ["SIM_1_LEFT_1_RIGHT", "SIM_2_LEFT_2_RIGHT"],
            "m15_missing_or_stale":
                "M15" in microbreak.frames_missing_or_stale,
            "experimental_cross_direction_or_prices_published": False,
            "numeric_source_owner_approved": False,
            "publisher_first_known_verified": False,
            "real_bidask_risk_approved": False,
            "source_d1_revision_hold_cleared": False,
            "action": "NO_SIGNAL",
            "stage": "UNVERIFIED",
            "provider_requests_added": 0,
            "drive_gets_added": 0,
            "drive_writes": 0,
            "broker_orders": 0,
        },
        "private_pivot_sensitivity": {
            "status": "TWO_SIM_ONLY_RESEARCH_POLICIES_NO_SIGNAL",
            "sim_research_only_profiles": [
                "SIM_1_LEFT_1_RIGHT", "SIM_2_LEFT_2_RIGHT"
            ],
            "frames_studied": list(f.frame for f in technical.frames),
            "frames_with_enough_contiguous_closed_history_by_profile": [
                [r.frame for r in pivot.studied[
                    i*len(technical.frames):(i+1)*len(technical.frames)]
                 if r.status ==
                    "PRIVATE_RESEARCH_RIGHT_BARS_CLOSED_NO_FIRST_KNOWN_PROOF"]
                for i in range(len(POLICY_WINDOWS))
            ],
            "frames_missing_or_stale": list(pivot.frames_missing_or_stale),
            "source_right_confirmed_only_after_candle_close": True,
            "publisher_first_known_verified": False,
            "sydney_d1_session_calendar_verified": False,
            "original_forex_numeric_pivot_policy_approved": False,
            "reported_pivot_prices_or_directions": False,
            "bidask_net_rr_available": False,
            "action": "NO_SIGNAL",
            "stage": "UNVERIFIED",
            "drive_reads_added": 0,
            "provider_requests": 0,
            "broker_orders": 0,
        },
        "private_multibar_research": {
            "status": "MULTIBAR_COMPUTED_PRIVATE_NO_VALUES_PUBLISHED",
            "frames_processed": len(multibar.frames),
            "frames_with_two_or_more_closed_candles": [
                f.frame for f in multibar.frames
                if f.observed_closed_candles >= 2
            ],
            "frames_with_insufficient_closed_history": [
                f.frame for f in multibar.frames
                if f.observed_closed_candles < 2
            ],
            "missing_or_stale_frames": list(
                multibar.frames_missing_or_stale),
            "sydney_d1_session_continuity_independently_proven": False,
            "published_raw_or_derived_price_values": False,
            "publisher_first_known_verified": False,
            "original_source_numeric_rules_approved": False,
            "source_licence_for_derived_market_values_verified": False,
            "confirmed_trend_or_pivot_proven": False,
            "bidask_net_rr_available": False,
            "action": "NO_SIGNAL",
            "stage": "UNVERIFIED",
            "provider_requests": 0,
            "drive_market_cache_writes": 0,
            "broker_orders": 0,
        },
        "private_ohlc_geometry": {
            "status": "COMPUTED_IN_MEMORY_NEVER_PUBLISHED",
            "source_side": "MID",
            "frames_computed": len(private_geometry.shapes),
            "frames_missing_or_stale": list(
                private_geometry.frames_missing_or_stale),
            "six_frame_technical_complete":
                private_geometry.technical_six_frame_complete,
            "single_candle_not_trend_or_confirmed_pivot": True,
            "prices_and_derived_values_published": False,
            "external_derived_data_rights_verified": False,
            "original_strategy_numeric_rules_approved": False,
            "source_first_known_proven": False,
            "bidask_execution_net_rr_available": False,
            "action": "NO_SIGNAL",
            "stage": "UNVERIFIED",
            "provider_requests": 0,
            "drive_price_cache_writes": 0,
            "broker_orders": 0,
        },
        "analysis_mode_decision": {
            "schema_version": source_mode.schema_version,
            "analysis_lane": source_mode.analysis_lane,
            "market_quote_mode": source_mode.market_quote_mode,
            "technical_status": source_mode.technical_status,
            "frames_missing_or_stale": list(
                source_mode.frames_missing_or_stale),
            "ohlc_research_implementation_may_proceed_offline":
                source_mode.ohlc_research_implementation_may_proceed_offline,
            "sealed_six_frame_context_complete":
                source_mode.sealed_six_frame_context_complete,
            "requires_bidask_for_closed_ohlc_pattern_research":
                source_mode.requires_bidask_for_closed_ohlc_pattern_research,
            "requires_bidask_for_executable_net_rr":
                source_mode.requires_bidask_for_executable_net_rr,
            "requires_mt4_or_mt5_terminal":
                source_mode.requires_mt4_or_mt5_terminal,
            "future_bidask_route": source_mode.future_bidask_route,
            "future_broker_connection_required":
                source_mode.future_broker_connection_required,
            "source_data_account_rights_verified":
                source_mode.source_data_account_rights_verified,
            "bidask_quote_observed_and_licensed":
                source_mode.bidask_quote_observed_and_licensed,
            "original_numeric_rules_approved":
                source_mode.original_numeric_rules_approved,
            "net_rr_status": source_mode.net_rr_status,
            "publishable_buy_sell": source_mode.publishable_buy_sell,
            "broker_order_integration": source_mode.broker_order_integration,
            "provider_requests": source_mode.provider_requests,
            "drive_price_cache_writes": source_mode.drive_price_cache_writes,
            "broker_orders": source_mode.broker_orders,
        },
        # This child report is an allowlisted safe projection: never raw OHLC,
        # source Drive IDs, credentials, candidate trade prices or live alerts.
        "signal_only_output": {
            "release_gate": release_gate,
            "schema_version": signal_only.schema_version,
            "action": signal_only.action,
            "stage": signal_only.stage,
            "technical_status": signal_only.technical_status,
            "quote_side": signal_only.quote_side,
            "frames_present": list(signal_only.frames_present),
            "frames_missing_or_stale": list(
                signal_only.frames_missing_or_stale),
            "reason_codes": list(signal_only.reason_codes),
            "evidence_fingerprint_sha256":
                signal_only.evidence_fingerprint_sha256,
            "zone_label": None,
            "entry_price": None,
            "stop_loss": None,
            "take_profit": None,
            "net_risk_reward": None,
            "publisher_first_known_utc": None,
            "source_numeric_rules_approved": False,
            "source_account_license_verified": False,
            "bid_ask_economics_approved": False,
            "historical_oos_approved": False,
            "may_publish_buy_sell": False,
            "may_trade": False,
        },
    }


def main() -> None:
    # No credentials loaded, no Drive access or network from denied dispatches.
    if not manual_dispatch_authorized(dict(os.environ)):
        print("MFX_V1_MANUAL_DRIVE_GET_ONLY_DISABLED_OWNER_GATE")
        return
    try:
        auth = _drive_auth_info()
        _require_oauth_cache_folders(auth)
        actual = _session(auth)
        receipt, gets = private_get_only_probe(
            actual, asof_utc=datetime.now(timezone.utc))
        # Never print PASS before all source/authority validation and JSON
        # encoding have succeeded. A failure must emit ONLY the FAIL marker.
        payload = safe_summary(receipt, drive_gets=gets)
        if receipt.private_revised_d1_six_tf is not None:
            payload["p211_private_revised_d1_research"] = (
                receipt.private_revised_d1_six_tf.public_summary())
        if receipt.private_observed_replay is not None:
            payload["p221_private_observed_replay"] = (
                receipt.private_observed_replay.public_summary())
        encoded = json.dumps(payload, sort_keys=True)
        if payload["status"] == D1_HOLD_PUBLIC_STATUS:
            print("MFX_V1_MANUAL_DRIVE_GET_ONLY_D1_QUARANTINED_NO_SIGNAL")
            print(encoded)
            # Explicit nonzero source-fitness HOLD, never a green audit.
            raise SystemExit(2)
        print("MFX_V1_MANUAL_DRIVE_GET_ONLY_TECHNICAL_AUDIT_PASS")
        print(encoded)
    except Exception:
        # Never leak private Drive object IDs, OAuth errors, URLs or raw prices
        # in Actions stderr. Failure must be nonzero, never a fake PASS.
        print("MFX_V1_MANUAL_DRIVE_GET_ONLY_FAILED_FAIL_CLOSED")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
