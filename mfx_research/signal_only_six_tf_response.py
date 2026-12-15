"""MFX 1.0: fail-closed signal-only presentation over sealed six-TF research.

Offline, read-only, typed rendering only. A sealed cache hash and a six-frame
technical receipt cannot authorize original-source numeric BUY/SELL, BID/ASK
economics, live first-known custody or trading. No provider/Drive/broker I/O.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from datetime import datetime, timedelta
from hashlib import sha256
import json
import re

from mfx_cache.td_m5_codec import PROVIDER, SYMBOL
from mfx_research.unified_modes import MfxMode
from mfx_research.six_tf_readonly_context import (
    FRAMES, VERSION as TECH_VERSION, ReadonlyTimeframeEvidence,
    SixTimeframeResearchReceipt,
)
from mfx_research.six_tf_sealed_archive_consumer import (
    VERSION as SEALED_VERSION, SealedArchiveSixTFReceipt,
    D1_HOLD_PUBLIC_STATUS, D1_KNOWN_SOURCE_REVISION_INCIDENT,
)

VERSION = "MFX_V1_SIGNAL_ONLY_SIX_TF_PRESENTATION_RESEARCH_V1"
SEALED_STATUS = "SEALED_READONLY_CACHE_TECHNICAL_RESEARCH_ONLY_NO_SIGNAL"
FULL_MODE = "FULL_BOUNDED_ALL_RAW_SHA"
ROLLING_MODE = "ROOT_PINNED_ALL_MANIFESTS_LATEST_256_CHUNKS"
_HEX = re.compile(r"[0-9a-f]{64}\Z")
_STATIC_BLOCKERS = (
    "ORIGINAL_SOURCE_NUMERIC_RULES_UNAPPROVED",
    "ACCOUNT_SPECIFIC_DATA_RIGHTS_UNVERIFIED",
    "PUBLISHER_FIRST_KNOWN_UNVERIFIED",
    "BID_ASK_SPREAD_COST_SL_TP_NET_RR_UNVERIFIED",
    "CAUSAL_OOS_AND_RELEASE_NOT_ACCEPTED",
)


@dataclass(frozen=True, slots=True)
class SignalOnlyResearchResponse:
    schema_version: str
    instrument: str
    asof_utc: str
    action: str
    stage: str
    technical_status: str
    quote_side: str
    source_provider: str
    frames_present: tuple[str, ...]
    frames_missing_or_stale: tuple[str, ...]
    reason_codes: tuple[str, ...]
    source_manifest_tips: tuple[tuple[str, str], ...]
    evidence_fingerprint_sha256: str
    # These are intentionally absent, not numeric zeroes or MID-derived prices.
    zone_label: None = None
    entry_price: None = None
    stop_loss: None = None
    take_profit: None = None
    net_risk_reward: None = None
    publisher_first_known_utc: None = None
    verified_original_numeric_rules: bool = False
    account_data_rights_verified: bool = False
    bidask_execution_costs_verified: bool = False
    historical_oos_verified: bool = False
    may_publish_buy_sell: bool = False
    may_trade: bool = False
    provider_requests: int = 0
    drive_cache_writes: int = 0
    broker_orders: int = 0


def _sha(value: str, field: str) -> None:
    if type(value) is not str or _HEX.fullmatch(value) is None:
        raise ValueError("V1_SIGNAL_ONLY_INVALID_SOURCE_SHA:" + field)


def _require_d1_epoch(receipt: SealedArchiveSixTFReceipt) -> None:
    epoch = receipt.active_d1_source_epoch
    old_tip = receipt.archived_v1_d1_manifest_tip_sha256
    composition = receipt.active_d1_composed_history_sha256
    old_rows = receipt.original_preincident_d1_rows_verified
    fresh_rows = receipt.new_epoch_d1_rows_in_context
    if (type(old_rows) is not int or type(fresh_rows) is not int
            or min(old_rows, fresh_rows) < 0):
        raise ValueError("V1_SIGNAL_ONLY_D1_EPOCH_COUNTS")
    if epoch == "LEGACY_D1_V1":
        if old_tip != "" or composition != "" or old_rows != 0 or fresh_rows != 0:
            raise ValueError("V1_SIGNAL_ONLY_D1_LEGACY_LINEAGE_DRIFT")
        return
    if (epoch not in ("P171_D1_FRESH_20261111", "P192_D1_FRESH_20261118")
            or receipt.status == D1_HOLD_PUBLIC_STATUS):
        raise ValueError("V1_SIGNAL_ONLY_D1_EPOCH_SCOPE_DRIFT")
    _sha(old_tip, "archived_v1_d1")
    if old_tip == receipt.d1_manifest_tip_sha256 or fresh_rows < 1:
        raise ValueError("V1_SIGNAL_ONLY_D1_EPOCH_LINEAGE_DRIFT")
    if epoch == "P171_D1_FRESH_20261111":
        _sha(composition, "d1_composed_history")
        if old_rows < 1:
            raise ValueError("V1_SIGNAL_ONLY_D1_P171_COMPOSITION_REQUIRED")
    elif composition != "" or old_rows != 0:
        raise ValueError("V1_SIGNAL_ONLY_D1_P192_NO_PRE_CUTOFF_SOURCE")


def _require_unprivileged(receipt: SealedArchiveSixTFReceipt) -> None:
    if type(receipt) is not SealedArchiveSixTFReceipt:
        raise TypeError("V1_SIGNAL_ONLY_TYPED_SEALED_RECEIPT_REQUIRED")
    t = receipt.technical
    if type(t) is not SixTimeframeResearchReceipt:
        raise TypeError("V1_SIGNAL_ONLY_TYPED_SEALED_RECEIPT_REQUIRED")
    if type(receipt.github_reviewed_m5_anchors_checked) is not bool:
        raise ValueError("V1_SIGNAL_ONLY_FORGED_SOURCE_OR_SIGNAL_AUTHORITY")
    source_hold = receipt.status == D1_HOLD_PUBLIC_STATUS
    if source_hold:
        if (receipt.github_reviewed_m5_anchors_checked is not True
                or receipt.native_d1_numeric_revision_quarantine_active is not True
                or receipt.private_signal_research_suppressed_by_d1_hold is not True
                or receipt.native_d1_numeric_revision_quarantine_incident !=
                    D1_KNOWN_SOURCE_REVISION_INCIDENT
                or any(getattr(receipt, name) is not None for name in (
                    "private_multibar", "private_pivot_sensitivity",
                    "private_m15_microbreak", "private_m15_prefix_replay",
                    "private_b2s2_source_readiness", "private_revised_d1_six_tf",
                    "private_observed_replay",
                ))):
            raise ValueError("V1_SIGNAL_ONLY_D1_SOURCE_HOLD_RECEIPT_DRIFT")
    elif (receipt.native_d1_numeric_revision_quarantine_active is not False
          or receipt.native_d1_numeric_revision_quarantine_incident != ""
          or receipt.private_signal_research_suppressed_by_d1_hold is not False):
        raise ValueError("V1_SIGNAL_ONLY_UNDECLARED_D1_SOURCE_HOLD")
    if (receipt.version != SEALED_VERSION
            or receipt.status not in (SEALED_STATUS, D1_HOLD_PUBLIC_STATUS)
            or t.version != TECH_VERSION or t.instrument != SYMBOL
            or t.source_provider != PROVIDER
            or t.action != "NO_SIGNAL" or t.stage != "UNVERIFIED"
            or receipt.may_publish_buy_sell is not False or receipt.may_trade is not False
            or receipt.provider_account_data_rights_verified is not False
            or receipt.source_first_known_time_proven is not False
            or receipt.independent_monotonic_witness_verified is not False
            or receipt.storage_reader_identity_independently_attested is not False
            or receipt.historical_asof_replay_proven is not False
            or receipt.source_numeric_entry_rules_approved is not False
            or receipt.bidask_costs_and_sl_tp_net_rr_approved is not False
            or type(receipt.provider_price_calls) is not int or receipt.provider_price_calls != 0
            or type(receipt.drive_cache_writes) is not int or receipt.drive_cache_writes != 0 or type(receipt.broker_orders) is not int or receipt.broker_orders != 0
            or t.may_publish_verified_buy_sell is not False or t.may_trade is not False
            or t.source_feed_subscription_verified is not False
            or t.archive_sha_independently_verified is not False
            or t.historical_asof_replay_proven is not False
            or t.forex_1to1_numerical_parity_verified is not False
            or t.entry_sl_tp_net_rr_approved is not False
            or type(t.provider_requests) is not int or t.provider_requests != 0
            or type(t.drive_market_cache_writes) is not int or t.drive_market_cache_writes != 0 or type(t.broker_orders) is not int or t.broker_orders != 0):
        raise ValueError("V1_SIGNAL_ONLY_FORGED_SOURCE_OR_SIGNAL_AUTHORITY")
    try:
        stamp = datetime.fromisoformat(t.asof_utc)
    except (TypeError, ValueError) as exc:
        raise ValueError("V1_SIGNAL_ONLY_INVALID_ASOF") from exc
    if (stamp.tzinfo is None or stamp.utcoffset() != timedelta(0)
            or not t.asof_utc.endswith("+00:00")):
        raise ValueError("V1_SIGNAL_ONLY_EXACT_UTC_ASOF_REQUIRED")
    if type(t.frames) is not tuple:
        raise ValueError("V1_SIGNAL_ONLY_SIX_FRAME_COVERAGE_DRIFT")
    if any(type(e) is not ReadonlyTimeframeEvidence for e in t.frames):
        raise ValueError("V1_SIGNAL_ONLY_FRAME_AUTHORITY_OR_SIDE_DRIFT")
    present = tuple(e.frame for e in t.frames)
    missing = t.missing_or_stale_frames
    if (type(missing) is not tuple
            or present != tuple(f for f in FRAMES if f in present)
            or len(set(present)) != len(present)
            or missing != tuple(f for f in FRAMES if f not in present)
            or type(t.total_frames) is not int
            or t.total_frames != len(present)
            or t.research_technical_context_complete is not (len(present) == 6)
            or t.status != ("SIX_TF_TECHNICAL_RESEARCH_READY_NO_SIGNAL"
                            if len(present) == 6 else "SIX_TF_MISSING_OR_STALE_NO_SIGNAL")):
        raise ValueError("V1_SIGNAL_ONLY_SIX_FRAME_COVERAGE_DRIFT")
    for e in t.frames:
        if (e.source_provider != PROVIDER or e.source_price_side != "MID"
                or e.verified_feed_subscription is not False
                or e.independently_verified_archive_custody is not False
                or e.source_numeric_strategy_approved is not False):
            raise ValueError("V1_SIGNAL_ONLY_FRAME_AUTHORITY_OR_SIDE_DRIFT")
        _sha(e.evidence_sha256, "frame_" + e.frame)
    _sha(t.input_m5_sha256, "technical_m5")
    for name, value in (("m5", receipt.m5_manifest_tip_sha256),
                        ("h4", receipt.h4_manifest_tip_sha256),
                        ("d1", receipt.d1_manifest_tip_sha256)):
        _sha(value, name)
    _require_d1_epoch(receipt)
    counts = (
        receipt.m5_manifest_pairs_full_sha, receipt.h4_manifest_pairs_full_sha,
        receipt.d1_manifest_pairs_full_sha, receipt.m5_total_archived_manifest_pairs,
        receipt.m5_total_manifest_parent_chain_verified,
        receipt.m5_historical_raw_chunks_not_reread,
    )
    if (any(type(n) is not int for n in counts)
            or receipt.m5_manifest_pairs_full_sha < 1
            or receipt.h4_manifest_pairs_full_sha < 1
            or receipt.d1_manifest_pairs_full_sha < 1
            or receipt.m5_sha_audit_mode not in (FULL_MODE, ROLLING_MODE)
            or receipt.m5_historical_raw_chunks_not_reread < 0
            or receipt.m5_total_archived_manifest_pairs != (
                receipt.m5_manifest_pairs_full_sha + receipt.m5_historical_raw_chunks_not_reread)
            or receipt.m5_total_manifest_parent_chain_verified != receipt.m5_total_archived_manifest_pairs):
        raise ValueError("V1_SIGNAL_ONLY_INVALID_SEALED_CHAIN_COUNTS")
    if receipt.m5_sha_audit_mode == FULL_MODE and (
            receipt.m5_full_historical_raw_sha_verified is not True
            or receipt.all_three_bounded_sha_chains_verified is not True
            or receipt.m5_recent_raw_sha_verified is not True
            or receipt.m5_historical_raw_chunks_not_reread != 0
            or receipt.m5_manifest_pairs_full_sha > 256):
        raise ValueError("V1_SIGNAL_ONLY_FORGED_FULL_SHA_MODE")
    if receipt.m5_sha_audit_mode == ROLLING_MODE and (
            receipt.m5_full_historical_raw_sha_verified is not False
            or receipt.all_three_bounded_sha_chains_verified is not False
            or receipt.m5_historical_raw_chunks_not_reread < 1
            or receipt.m5_recent_raw_sha_verified is not True
            or receipt.m5_manifest_pairs_full_sha != 256
            or receipt.m5_total_archived_manifest_pairs > 1024):
        raise ValueError("V1_SIGNAL_ONLY_FORGED_ROLLING_SHA_MODE")


def build_signal_only_research_response(
    receipt: SealedArchiveSixTFReceipt,
) -> SignalOnlyResearchResponse:
    """Render technical cache evidence without ever promoting a market action."""
    _require_unprivileged(receipt)
    technical = receipt.technical
    present = tuple(frame.frame for frame in technical.frames)
    missing = technical.missing_or_stale_frames
    reasons: list[str] = []
    if receipt.status == D1_HOLD_PUBLIC_STATUS:
        reasons.append(D1_HOLD_PUBLIC_STATUS)
    if missing:
        reasons.extend("FRAME_MISSING_OR_STALE_" + frame for frame in missing)
    if receipt.m5_sha_audit_mode == ROLLING_MODE:
        reasons.append("OLDER_M5_RAW_CHUNKS_NOT_REREAD")
    if not receipt.github_reviewed_m5_anchors_checked:
        reasons.append("M5_SOURCE_ANCHORS_SYNTHETIC_OR_UNREVIEWED")
    reasons.extend(_STATIC_BLOCKERS)
    tips = (
        ("M5", receipt.m5_manifest_tip_sha256),
        ("H4", receipt.h4_manifest_tip_sha256),
        ("D1", receipt.d1_manifest_tip_sha256),
    )
    payload = {
        "schema": VERSION, "asof": technical.asof_utc, "instrument": SYMBOL,
        "tips": tips, "m5_typed_sha": technical.input_m5_sha256,
        # The same tip can be presented with a different audited coverage
        # scope. Bind that scope, not just the prices/manifest identities.
        "audit_scope": {
            "m5_mode": receipt.m5_sha_audit_mode,
            "m5_verified_pairs": receipt.m5_manifest_pairs_full_sha,
            "m5_total_pairs": receipt.m5_total_archived_manifest_pairs,
            "m5_parent_verified": receipt.m5_total_manifest_parent_chain_verified,
            "m5_unread_raw": receipt.m5_historical_raw_chunks_not_reread,
            "h4_verified_pairs": receipt.h4_manifest_pairs_full_sha,
            "d1_verified_pairs": receipt.d1_manifest_pairs_full_sha,
        },
        "d1_epoch_lineage": (
            receipt.active_d1_source_epoch,
            receipt.archived_v1_d1_manifest_tip_sha256,
            receipt.active_d1_composed_history_sha256,
            receipt.original_preincident_d1_rows_verified,
            receipt.new_epoch_d1_rows_in_context,
        ),
        "frames": [(e.frame, e.source_label, e.evidence_sha256)
                   for e in technical.frames],
        "missing": missing, "reasons": reasons,
    }
    if receipt.status == D1_HOLD_PUBLIC_STATUS:
        payload["known_d1_quarantine_incident"] = (
            D1_KNOWN_SOURCE_REVISION_INCIDENT)
    fingerprint = sha256(json.dumps(
        payload, sort_keys=True, separators=(",", ":"), ensure_ascii=True,
    ).encode("utf-8")).hexdigest()
    return SignalOnlyResearchResponse(
        schema_version=VERSION, instrument=SYMBOL, asof_utc=technical.asof_utc,
        action="NO_SIGNAL", stage="UNVERIFIED",
        technical_status=(
            "SIX_TF_SOURCE_QUARANTINED_NO_SIGNAL"
            if receipt.status == D1_HOLD_PUBLIC_STATUS
            else "SIX_TF_COMPLETE_RESEARCH_ONLY"
            if not missing else "SIX_TF_INCOMPLETE_RESEARCH_ONLY"
        ),
        quote_side="MID", source_provider=PROVIDER,
        frames_present=present, frames_missing_or_stale=missing,
        reason_codes=tuple(reasons), source_manifest_tips=tips,
        evidence_fingerprint_sha256=fingerprint,
    )


class ReleaseEvidenceScope(str, Enum):
    CURRENT_SIX_TF = "CURRENT_SIX_TF_TECHNICAL"
    ORIGINAL_CLOCK_REPLAY = "ORIGINAL_CLOCK_ARCHIVE_REPLAY"


class CalibrationDisposition(str, Enum):
    NOT_EVALUATED = "NOT_EVALUATED"
    NO_PROFILE = "NO_QUALIFIED_PROFILE"
    PRIVATE_PROFILE = "PRIVATE_PROFILE_UNQUALIFIED"


def unqualified_release_output(
    *, mode: MfxMode, scope: ReleaseEvidenceScope,
    calibration: CalibrationDisposition,
) -> dict[str, object]:
    """One safe signal-only contract for Research, Validation and Production.

    Rendering a denied Production state is not running a production candidate.
    A private selected profile never establishes release authority.
    """
    if (type(mode) is not MfxMode or type(scope) is not ReleaseEvidenceScope
            or type(calibration) is not CalibrationDisposition):
        raise TypeError("P1190_TYPED_RELEASE_OUTPUT_REQUIRED")
    if ((scope is ReleaseEvidenceScope.CURRENT_SIX_TF)
            != (calibration is CalibrationDisposition.NOT_EVALUATED)):
        raise ValueError("P1190_CALIBRATION_SCOPE_DRIFT")
    reasons = list(_STATIC_BLOCKERS)
    reasons.append("OPTION_B_" + calibration.value)
    reasons.extend(("INDEPENDENT_PROFILE_FREEZE_UNVERIFIED",
                    "D1_SESSION_REVISION_AND_SOURCE_CUSTODY_UNQUALIFIED"))
    if mode is MfxMode.PRODUCTION:
        reasons.append("PRODUCTION_PROFILE_NOT_QUALIFIED")
    return {
        "schema_version": "MFX_RELEASE_SIGNAL_ONLY_V1",
        "instrument": SYMBOL, "mode": mode.value, "evidence_scope": scope.value,
        "calibration_status": calibration.value,
        "action": "NO_SIGNAL", "stage": "UNVERIFIED",
        "release_status": "NOT_QUALIFIED", "quote_side": "MID",
        "reason_codes": reasons,
        "zone_label": None, "entry_price": None, "stop_loss": None,
        "take_profit": None, "net_risk_reward": None,
        "publisher_first_known_utc": None,
        "source_admission": False, "historical_oos_qualified": False,
        "numeric_policy_approved": False, "may_publish_buy_sell": False,
        "may_trade": False, "broker_orders": 0,
    }
