"""Hermetic tests of signal-only six-TF rendering: never BUY/SELL or fills."""
from dataclasses import replace
from unittest import TestCase

from mfx_cache.td_m5_codec import PROVIDER
from mfx_research.six_tf_readonly_context import (
    FRAMES, VERSION as TECH_VERSION, ReadonlyTimeframeEvidence,
    SixTimeframeResearchReceipt,
)
from mfx_research.six_tf_sealed_archive_consumer import (
    VERSION as SEALED_VERSION, SealedArchiveSixTFReceipt,
    D1_HOLD_PUBLIC_STATUS, D1_KNOWN_SOURCE_REVISION_INCIDENT,
)
from mfx_research.signal_only_six_tf_response import (
    FULL_MODE, ROLLING_MODE, build_signal_only_research_response,
)

HEX = "a" * 64
ASOF = "2026-11-12T12:01:00+00:00"


def technical(frames=FRAMES):
    evidence = tuple(ReadonlyTimeframeEvidence(
        frame=frame, source_provider=PROVIDER, source_price_side="MID",
        time_basis="EXCHANGE_LOCAL_SESSION_DATE" if frame == "D1"
                   else "UTC_INTRADAY_WINDOW",
        source_label="2026-11-11" if frame == "D1"
                     else "2026-11-12T11:00:00+00:00",
        end_utc=None if frame == "D1" else "2026-11-12T12:00:00+00:00",
        open="1.1", high="1.2", low="1.0", close="1.1",
        source_bar_count=1, evidence_sha256=HEX, native=frame in ("M5","H4","D1"),
    ) for frame in frames)
    complete = len(frames) == 6
    return SixTimeframeResearchReceipt(
        version=TECH_VERSION, action="NO_SIGNAL", stage="UNVERIFIED",
        status=("SIX_TF_TECHNICAL_RESEARCH_READY_NO_SIGNAL" if complete
                else "SIX_TF_MISSING_OR_STALE_NO_SIGNAL"),
        asof_utc=ASOF, instrument="EUR/USD", source_provider=PROVIDER,
        input_m5_sha256=HEX, frames=evidence,
        missing_or_stale_frames=tuple(f for f in FRAMES if f not in frames),
        total_frames=len(frames), research_technical_context_complete=complete,
    )


def sealed(t=None, **kwargs):
    base = SealedArchiveSixTFReceipt(
        version=SEALED_VERSION,
        status="SEALED_READONLY_CACHE_TECHNICAL_RESEARCH_ONLY_NO_SIGNAL",
        technical=technical() if t is None else t,
        m5_manifest_pairs_full_sha=2, h4_manifest_pairs_full_sha=2,
        d1_manifest_pairs_full_sha=2, m5_manifest_tip_sha256=HEX,
        h4_manifest_tip_sha256="b"*64, d1_manifest_tip_sha256="c"*64,
        all_three_bounded_sha_chains_verified=True,
        github_reviewed_m5_anchors_checked=True,
        m5_sha_audit_mode=FULL_MODE,
        m5_total_manifest_parent_chain_verified=2,
        m5_total_archived_manifest_pairs=2,
        m5_historical_raw_chunks_not_reread=0,
        m5_full_historical_raw_sha_verified=True,
        m5_recent_raw_sha_verified=True,
    )
    return replace(base, **kwargs)


class SignalOnlySixTFResponseTests(TestCase):
    def test_complete_research_does_not_publish_market_action(self):
        r = build_signal_only_research_response(sealed())
        self.assertEqual((r.action, r.stage), ("NO_SIGNAL", "UNVERIFIED"))
        self.assertEqual(r.frames_present, FRAMES)
        self.assertEqual(r.frames_missing_or_stale, ())
        self.assertEqual(r.technical_status, "SIX_TF_COMPLETE_RESEARCH_ONLY")
        self.assertFalse(r.may_publish_buy_sell)
        self.assertFalse(r.may_trade)

    def test_no_invented_zone_prices_costs_first_known(self):
        r = build_signal_only_research_response(sealed())
        self.assertIsNone(r.zone_label)
        self.assertIsNone(r.entry_price)
        self.assertIsNone(r.stop_loss)
        self.assertIsNone(r.take_profit)
        self.assertIsNone(r.net_risk_reward)
        self.assertIsNone(r.publisher_first_known_utc)

    def test_independent_external_gates_are_explicit(self):
        r = build_signal_only_research_response(sealed())
        self.assertIn("ORIGINAL_SOURCE_NUMERIC_RULES_UNAPPROVED",r.reason_codes)
        self.assertIn("ACCOUNT_SPECIFIC_DATA_RIGHTS_UNVERIFIED",r.reason_codes)
        self.assertIn("BID_ASK_SPREAD_COST_SL_TP_NET_RR_UNVERIFIED",r.reason_codes)
        self.assertIn("CAUSAL_OOS_AND_RELEASE_NOT_ACCEPTED",r.reason_codes)
        self.assertIn("PUBLISHER_FIRST_KNOWN_UNVERIFIED",r.reason_codes)

    def test_empty_provider_drive_broker_side_effects(self):
        r = build_signal_only_research_response(sealed())
        self.assertEqual((r.provider_requests,r.drive_cache_writes,r.broker_orders),
                         (0,0,0))

    def test_missing_m5_m15_explicit_and_not_silent_completion(self):
        t=technical(("M30","H1","H4","D1"))
        r=build_signal_only_research_response(sealed(t))
        self.assertEqual(r.frames_missing_or_stale,("M5","M15"))
        self.assertIn("FRAME_MISSING_OR_STALE_M5",r.reason_codes)
        self.assertIn("FRAME_MISSING_OR_STALE_M15",r.reason_codes)
        self.assertEqual(r.technical_status,"SIX_TF_INCOMPLETE_RESEARCH_ONLY")

    def test_rolling_sha_cannot_claim_full_historical_raw(self):
        rec=sealed(
            m5_sha_audit_mode=ROLLING_MODE,
            m5_manifest_pairs_full_sha=256,
            m5_total_manifest_parent_chain_verified=300,
            m5_total_archived_manifest_pairs=300,
            m5_historical_raw_chunks_not_reread=44,
            m5_full_historical_raw_sha_verified=False,
            all_three_bounded_sha_chains_verified=False,
        )
        r=build_signal_only_research_response(rec)
        self.assertIn("OLDER_M5_RAW_CHUNKS_NOT_REREAD",r.reason_codes)
        self.assertEqual(r.action,"NO_SIGNAL")

    def test_synthetic_source_anchors_marked(self):
        r=build_signal_only_research_response(
            sealed(github_reviewed_m5_anchors_checked=False))
        self.assertIn("M5_SOURCE_ANCHORS_SYNTHETIC_OR_UNREVIEWED",r.reason_codes)

    def test_response_fingerprint_deterministic_and_sha_changed(self):
        r=build_signal_only_research_response(sealed())
        self.assertEqual(r.evidence_fingerprint_sha256,
                         build_signal_only_research_response(sealed()).evidence_fingerprint_sha256)
        other=build_signal_only_research_response(sealed(d1_manifest_tip_sha256="d"*64))
        self.assertNotEqual(r.evidence_fingerprint_sha256,other.evidence_fingerprint_sha256)

    def test_forged_buy_action_rejected(self):
        with self.assertRaisesRegex(ValueError,"FORGED_SOURCE_OR_SIGNAL_AUTHORITY"):
            build_signal_only_research_response(sealed(replace(technical(),action="BUY")))

    def test_forged_permission_or_numeric_gate_rejected(self):
        for key in ("may_publish_buy_sell","provider_account_data_rights_verified",
                    "source_first_known_time_proven","source_numeric_entry_rules_approved",
                    "bidask_costs_and_sl_tp_net_rr_approved","may_trade"):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError,"FORGED_SOURCE"):
                build_signal_only_research_response(sealed(**{key:True}))

    def test_typed_frame_bid_injection_rejected(self):
        t=technical()
        bad=replace(t.frames[0],source_price_side="BID")
        with self.assertRaisesRegex(ValueError,"FRAME_AUTHORITY_OR_SIDE"):
            build_signal_only_research_response(sealed(replace(t,frames=(bad,)+t.frames[1:])))

    def test_fake_six_frame_coverage_rejected(self):
        t=technical(("M5","M15","M30","H1","H4"))
        with self.assertRaisesRegex(ValueError,"SIX_FRAME_COVERAGE_DRIFT"):
            build_signal_only_research_response(
                sealed(replace(t,missing_or_stale_frames=())))

    def test_malformed_manifest_sha_rejected(self):
        with self.assertRaisesRegex(ValueError,"INVALID_SOURCE_SHA"):
            build_signal_only_research_response(sealed(m5_manifest_tip_sha256="abc"))

    def test_invalid_utc_asof_rejected(self):
        for stamp in ("2026-11-12T19:01:00+07:00","2026-11-12T12:01:00"):
            with self.subTest(stamp=stamp), self.assertRaisesRegex(ValueError,"ASOF"):
                build_signal_only_research_response(sealed(replace(technical(),asof_utc=stamp)))

    def test_forged_full_sha_mode_rejected(self):
        with self.assertRaisesRegex(ValueError,"FORGED_FULL_SHA_MODE"):
            build_signal_only_research_response(
                sealed(m5_full_historical_raw_sha_verified=False))

    def test_forged_rolling_historical_sha_rejected(self):
        with self.assertRaisesRegex(ValueError,"FORGED_ROLLING_SHA_MODE"):
            build_signal_only_research_response(
                sealed(m5_sha_audit_mode=ROLLING_MODE,
                       m5_total_manifest_parent_chain_verified=300,
                       m5_total_archived_manifest_pairs=300,
                       m5_manifest_pairs_full_sha=256,
                       m5_historical_raw_chunks_not_reread=44))

    def test_invalid_chain_counts_rejected(self):
        with self.assertRaisesRegex(ValueError,"INVALID_SEALED_CHAIN_COUNTS"):
            build_signal_only_research_response(
                sealed(m5_total_manifest_parent_chain_verified=1))

    def test_immutable_result(self):
        r=build_signal_only_research_response(sealed())
        with self.assertRaises(Exception):
            r.action="BUY"

    def test_p348_typed_receipt_before_dereference_and_exact_frame_accounting(self):
        for bad in (None, {}, object()):
            with self.subTest(bad=type(bad)), self.assertRaisesRegex(
                    TypeError, "TYPED_SEALED_RECEIPT"):
                build_signal_only_research_response(bad)
        with self.assertRaisesRegex(TypeError, "TYPED_SEALED_RECEIPT"):
            build_signal_only_research_response(sealed(t=None, technical=object()))
        for frames in (None, [], iter(())):
            with self.subTest(frames=type(frames)), self.assertRaisesRegex(
                    ValueError, "SIX_FRAME_COVERAGE_DRIFT"):
                build_signal_only_research_response(sealed(replace(technical(), frames=frames)))
        with self.assertRaisesRegex(ValueError, "FRAME_AUTHORITY_OR_SIDE_DRIFT"):
            build_signal_only_research_response(sealed(replace(technical(), frames=(object(),))))
        for bad in (replace(technical(("M5",)), total_frames=True),
                    replace(technical(), research_technical_context_complete=1)):
            with self.assertRaisesRegex(ValueError, "SIX_FRAME_COVERAGE_DRIFT"):
                build_signal_only_research_response(sealed(bad))
        self.assertEqual(build_signal_only_research_response(sealed()).frames_present, FRAMES)

    def test_p349_chain_counts_conserve_full_and_unread_coverage(self):
        for delta in ({"m5_manifest_pairs_full_sha": True},
                      {"h4_manifest_pairs_full_sha": 2.0},
                      {"m5_historical_raw_chunks_not_reread": False},
                      {"m5_total_archived_manifest_pairs": 3,
                       "m5_total_manifest_parent_chain_verified": 3}):
            with self.subTest(delta=delta), self.assertRaisesRegex(
                    ValueError, "INVALID_SEALED_CHAIN_COUNTS"):
                build_signal_only_research_response(sealed(**delta))
        for delta in ({"m5_recent_raw_sha_verified": False},
                      {"m5_full_historical_raw_sha_verified": 1},
                      {"m5_manifest_pairs_full_sha": 257,
                       "m5_total_archived_manifest_pairs": 257,
                       "m5_total_manifest_parent_chain_verified": 257}):
            with self.subTest(delta=delta), self.assertRaisesRegex(
                    ValueError, "FORGED_FULL_SHA_MODE"):
                build_signal_only_research_response(sealed(**delta))
        rolling = sealed(m5_sha_audit_mode=ROLLING_MODE,
                         m5_manifest_pairs_full_sha=256,
                         m5_total_archived_manifest_pairs=300,
                         m5_total_manifest_parent_chain_verified=300,
                         m5_historical_raw_chunks_not_reread=44,
                         m5_full_historical_raw_sha_verified=False,
                         all_three_bounded_sha_chains_verified=False)
        self.assertEqual(build_signal_only_research_response(rolling).action, "NO_SIGNAL")
        with self.assertRaisesRegex(ValueError, "INVALID_SEALED_CHAIN_COUNTS"):
            build_signal_only_research_response(replace(rolling, m5_historical_raw_chunks_not_reread=43))
        for delta in ({"m5_manifest_pairs_full_sha": 255,
                       "m5_historical_raw_chunks_not_reread": 45},
                      {"m5_total_archived_manifest_pairs": 1025,
                       "m5_total_manifest_parent_chain_verified": 1025,
                       "m5_historical_raw_chunks_not_reread": 769}):
            with self.subTest(delta=delta), self.assertRaisesRegex(
                    ValueError, "FORGED_ROLLING_SHA_MODE"):
                build_signal_only_research_response(replace(rolling, **delta))

    def test_p350_fingerprint_binds_audit_coverage_even_with_same_manifest_tips(self):
        baseline = build_signal_only_research_response(sealed())
        for changes in ({"h4_manifest_pairs_full_sha": 3},
                        {"d1_manifest_pairs_full_sha": 3},
                        {"m5_manifest_pairs_full_sha": 3,
                         "m5_total_archived_manifest_pairs": 3,
                         "m5_total_manifest_parent_chain_verified": 3}):
            with self.subTest(changes=changes):
                altered = build_signal_only_research_response(sealed(**changes))
                self.assertEqual(altered.source_manifest_tips, baseline.source_manifest_tips)
                self.assertNotEqual(altered.evidence_fingerprint_sha256,
                                    baseline.evidence_fingerprint_sha256)
                self.assertEqual(altered.action, "NO_SIGNAL")
        self.assertEqual(build_signal_only_research_response(sealed()), baseline)

    def test_p351_renderer_binds_and_validates_d1_epoch_lineage(self):
        baseline = build_signal_only_research_response(sealed())
        nov18 = sealed(active_d1_source_epoch="P192_D1_FRESH_20261118",
                       archived_v1_d1_manifest_tip_sha256="d"*64,
                       new_epoch_d1_rows_in_context=1)
        r = build_signal_only_research_response(nov18)
        self.assertNotEqual(r.evidence_fingerprint_sha256,
                            baseline.evidence_fingerprint_sha256)
        self.assertEqual(r.action, "NO_SIGNAL")
        for bad in (replace(nov18, original_preincident_d1_rows_verified=1),
                    replace(nov18, active_d1_composed_history_sha256=HEX),
                    replace(nov18, new_epoch_d1_rows_in_context=True),
                    replace(nov18, new_epoch_d1_rows_in_context=0),
                    replace(nov18, archived_v1_d1_manifest_tip_sha256="c"*64),
                    replace(nov18, active_d1_source_epoch="UNKNOWN"),
                    sealed(original_preincident_d1_rows_verified=1)):
            with self.subTest(bad=bad.active_d1_source_epoch), self.assertRaisesRegex(
                    ValueError, "D1_"):
                build_signal_only_research_response(bad)
        nov11 = replace(nov18, active_d1_source_epoch="P171_D1_FRESH_20261111",
                        active_d1_composed_history_sha256=HEX,
                        original_preincident_d1_rows_verified=2)
        self.assertEqual(build_signal_only_research_response(nov11).action, "NO_SIGNAL")
        with self.assertRaisesRegex(ValueError, "D1_P171_COMPOSITION_REQUIRED"):
            build_signal_only_research_response(replace(nov11, original_preincident_d1_rows_verified=0))

    def test_p352_held_receipt_denies_every_private_research_branch(self):
        held = sealed(status=D1_HOLD_PUBLIC_STATUS,
                      native_d1_numeric_revision_quarantine_active=True,
                      native_d1_numeric_revision_quarantine_incident=D1_KNOWN_SOURCE_REVISION_INCIDENT,
                      private_signal_research_suppressed_by_d1_hold=True)
        result = build_signal_only_research_response(held)
        self.assertEqual(result.technical_status, "SIX_TF_SOURCE_QUARANTINED_NO_SIGNAL")
        for name in ("private_multibar", "private_pivot_sensitivity",
                     "private_m15_microbreak", "private_m15_prefix_replay",
                     "private_b2s2_source_readiness", "private_revised_d1_six_tf",
                     "private_observed_replay"):
            with self.subTest(name=name), self.assertRaisesRegex(
                    ValueError, "D1_SOURCE_HOLD_RECEIPT_DRIFT"):
                build_signal_only_research_response(replace(held, **{name: object()}))

    def test_p353_exact_authority_and_zero_counter_types(self):
        for changes in ({"may_trade": 0}, {"provider_account_data_rights_verified": None},
                        {"broker_orders": False}, {"drive_cache_writes": 0.0},
                        {"github_reviewed_m5_anchors_checked": 1}):
            with self.subTest(changes=changes), self.assertRaisesRegex(
                    ValueError, "FORGED_SOURCE"):
                build_signal_only_research_response(sealed(**changes))
        for changes in ({"may_publish_verified_buy_sell": 0},
                        {"provider_requests": False}, {"broker_orders": 0.0}):
            with self.subTest(changes=changes), self.assertRaisesRegex(
                    ValueError, "FORGED_SOURCE"):
                build_signal_only_research_response(sealed(replace(technical(), **changes)))
        t = technical()
        bad = replace(t.frames[0], verified_feed_subscription=None)
        with self.assertRaisesRegex(ValueError, "FRAME_AUTHORITY_OR_SIDE"):
            build_signal_only_research_response(sealed(replace(t, frames=(bad,)+t.frames[1:])))
        self.assertEqual(build_signal_only_research_response(sealed()).broker_orders, 0)


class P1190Tests(TestCase):
    def test_one_release_contract_across_modes_never_promotes_private_profile(self):
        from mfx_research.unified_modes import MfxMode
        from mfx_research.signal_only_six_tf_response import (
            ReleaseEvidenceScope, CalibrationDisposition, unqualified_release_output,
        )
        for mode in MfxMode:
            result = unqualified_release_output(
                mode=mode,scope=ReleaseEvidenceScope.ORIGINAL_CLOCK_REPLAY,
                calibration=CalibrationDisposition.PRIVATE_PROFILE)
            self.assertEqual(result["mode"],mode.value)
            self.assertEqual(result["action"],"NO_SIGNAL")
            self.assertEqual(result["release_status"],"NOT_QUALIFIED")
            self.assertIs(result["may_publish_buy_sell"],False)
            self.assertIsNone(result["entry_price"])
            self.assertIsNone(result["net_risk_reward"])
            self.assertEqual("PRODUCTION_PROFILE_NOT_QUALIFIED" in result["reason_codes"],
                             mode is MfxMode.PRODUCTION)
        with self.assertRaises(TypeError):
            unqualified_release_output(mode="PRODUCTION",
                scope=ReleaseEvidenceScope.CURRENT_SIX_TF,
                calibration=CalibrationDisposition.NOT_EVALUATED)
        with self.assertRaises(ValueError):
            unqualified_release_output(mode=MfxMode.RESEARCH,
                scope=ReleaseEvidenceScope.CURRENT_SIX_TF,
                calibration=CalibrationDisposition.PRIVATE_PROFILE)
