# MFX H3 — Provisional whole-module review matrix

This is static prioritization, NOT a human code quality verdict.
KEEP means no threshold breached, NOT error-free. IMPROVE means inspect
before any behavioral refactor. REPLACE and REMOVE are never automatic;
these require separate consumer, migration and rollback evidence.

| Module | Group | LOC | Max branch | Longest function | Consumers | Proposed | Flags |
| --- | --- | ---: | ---: | ---: | ---: | --- | --- |
| forex_trading.__init__ | forex_trading | 12 | 0 | 0 | 0 | KEEP | none |
| forex_trading.account_data_review | forex_trading | 270 | 36 | 109 | 1 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| forex_trading.cache_core | forex_trading | 302 | 21 | 58 | 9 | IMPROVE | HIGH_BRANCH_SCORE |
| forex_trading.cache_dependency | forex_trading | 142 | 10 | 26 | 0 | KEEP | none |
| forex_trading.cache_indicators | forex_trading | 60 | 19 | 39 | 1 | KEEP | none |
| forex_trading.cache_storage_review | forex_trading | 203 | 12 | 36 | 4 | KEEP | none |
| forex_trading.catalog | forex_trading | 48 | 5 | 11 | 7 | KEEP | none |
| forex_trading.google_drive_wire_contract | forex_trading | 226 | 8 | 56 | 0 | KEEP | none |
| forex_trading.market_data | forex_trading | 213 | 17 | 40 | 57 | KEEP | HIGH_FAN_IN |
| forex_trading.model | forex_trading | 72 | 6 | 10 | 25 | KEEP | HIGH_FAN_IN |
| forex_trading.pipeline | forex_trading | 38 | 3 | 5 | 0 | KEEP | none |
| forex_trading.provider_delta_contract | forex_trading | 288 | 24 | 72 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| forex_trading.quotes | forex_trading | 88 | 11 | 20 | 52 | KEEP | HIGH_FAN_IN |
| forex_trading.release_readiness | forex_trading | 181 | 12 | 25 | 0 | KEEP | none |
| forex_trading.scan_contract | forex_trading | 77 | 17 | 49 | 3 | KEEP | none |
| forex_trading.scan_selection | forex_trading | 78 | 9 | 50 | 0 | KEEP | none |
| forex_trading.side_pair | forex_trading | 110 | 29 | 63 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| forex_trading.source_calendar | forex_trading | 167 | 19 | 40 | 1 | KEEP | none |
| forex_trading.source_qualification | forex_trading | 228 | 25 | 84 | 2 | IMPROVE | HIGH_BRANCH_SCORE |
| forex_trading.source_stream_binding | forex_trading | 140 | 15 | 68 | 1 | KEEP | none |
| forex_trading.synthetic_cache_failure_paths | forex_trading | 184 | 18 | 63 | 0 | KEEP | none |
| forex_trading.synthetic_drive_cache_staging | forex_trading | 27 | 0 | 0 | 0 | KEEP | none |
| forex_trading.synthetic_drive_cache_store | forex_trading | 146 | 13 | 45 | 2 | KEEP | none |
| forex_trading.synthetic_drive_receipt_validation | forex_trading | 161 | 24 | 70 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| forex_trading.synthetic_drive_scan_orchestrator | forex_trading | 140 | 28 | 102 | 1 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| forex_trading.synthetic_evidence_lineage | forex_trading | 315 | 33 | 109 | 0 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| forex_trading.synthetic_scan_workload | forex_trading | 186 | 17 | 91 | 1 | IMPROVE | FUNCTION_90_PLUS |
| forex_trading.synthetic_source_custody | forex_trading | 160 | 14 | 32 | 0 | KEEP | none |
| forex_trading.tzif_attestation | forex_trading | 125 | 14 | 36 | 0 | KEEP | none |
| forex_trading.versioning | forex_trading | 52 | 5 | 13 | 2 | KEEP | none |
| mfx_cache.__init__ | mfx_cache | 1 | 0 | 0 | 0 | KEEP | none |
| mfx_cache.h4_shadow | mfx_cache | 205 | 39 | 68 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.native_d1_epoch_20261118 | mfx_cache | 396 | 38 | 70 | 10 | IMPROVE | HIGH_BRANCH_SCORE, HIGH_FAN_IN |
| mfx_cache.native_d1_fresh_epoch | mfx_cache | 386 | 38 | 66 | 5 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.native_d1_quarantine_readonly | mfx_cache | 101 | 28 | 83 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.native_d1_quarantine_stage | mfx_cache | 295 | 27 | 67 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.native_fx_htf | mfx_cache | 204 | 39 | 104 | 27 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE, HIGH_FAN_IN |
| mfx_cache.native_htf_archive | mfx_cache | 317 | 33 | 89 | 10 | IMPROVE | HIGH_BRANCH_SCORE, HIGH_FAN_IN |
| mfx_cache.native_htf_incremental | mfx_cache | 181 | 24 | 83 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.native_htf_revision_candidate | mfx_cache | 273 | 40 | 129 | 1 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_cache.native_htf_revision_diagnostics | mfx_cache | 84 | 23 | 63 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.native_htf_sha_forensics | mfx_cache | 162 | 20 | 76 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.p180_d1_overlap_diagnosis | mfx_cache | 84 | 21 | 65 | 2 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.p183_p171_changed_sha_h4_isolation | mfx_cache | 64 | 15 | 38 | 0 | KEEP | none |
| mfx_cache.p185_p171_d1_revision_review | mfx_cache | 232 | 38 | 76 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.p186_p171_revision_observation_lineage | mfx_cache | 227 | 32 | 67 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.p200_p192_d1_sha_diff_forensics | mfx_cache | 131 | 37 | 108 | 2 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_cache.p202_p192_h4_only_isolation | mfx_cache | 90 | 28 | 58 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.p204_p192_d1_revision_review | mfx_cache | 250 | 29 | 77 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.p207_p192_d1_disjoint_research_fork | mfx_cache | 182 | 31 | 81 | 2 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.p208_p192_revision_vintage_dryrun | mfx_cache | 226 | 33 | 100 | 1 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_cache.p209_d1_revision_snapshot_cache | mfx_cache | 152 | 7 | 72 | 0 | KEEP | none |
| mfx_cache.td_m5_codec | mfx_cache | 276 | 30 | 50 | 42 | IMPROVE | HIGH_BRANCH_SCORE, HIGH_FAN_IN |
| mfx_cache.v2_batch_commit | mfx_cache | 385 | 19 | 59 | 5 | KEEP | none |
| mfx_cache.v2_engine | mfx_cache | 503 | 26 | 66 | 14 | IMPROVE | FILE_500_PLUS, HIGH_BRANCH_SCORE, HIGH_FAN_IN |
| mfx_cache.v2_warm_promotion | mfx_cache | 326 | 20 | 71 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.v3_hot_overlay | mfx_cache | 300 | 42 | 81 | 2 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.v3_offline_preflight | mfx_cache | 101 | 9 | 68 | 0 | KEEP | none |
| mfx_cache.v3_sealed_index | mfx_cache | 377 | 41 | 76 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_cache.v3_synthetic_drive_stage | mfx_cache | 177 | 28 | 57 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.__init__ | mfx_research | 1 | 0 | 0 | 0 | KEEP | none |
| mfx_research.b2_s2_source_computation_crosswalk | mfx_research | 247 | 45 | 57 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.bidask_cost_aware_sim_risk | mfx_research | 200 | 19 | 79 | 11 | KEEP | HIGH_FAN_IN |
| mfx_research.causal_multitf_context | mfx_research | 251 | 42 | 100 | 27 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE, HIGH_FAN_IN |
| mfx_research.confirmed_swings | mfx_research | 325 | 57 | 153 | 16 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE, HIGH_FAN_IN |
| mfx_research.hourly_source_freshness | mfx_research | 142 | 30 | 123 | 0 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.mfx_b2s2_confirmed_policy_v2 | mfx_research | 312 | 37 | 105 | 18 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE, HIGH_FAN_IN |
| mfx_research.mfx_b2s2_independent_policy_draft | mfx_research | 271 | 27 | 61 | 8 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.offline_ema_signals | mfx_research | 158 | 34 | 90 | 14 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE, HIGH_FAN_IN |
| mfx_research.ohlc_first_optional_bidask_policy | mfx_research | 136 | 37 | 61 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.option_b_v2_bidask_replay_bridge | mfx_research | 261 | 30 | 107 | 2 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.option_b_v2_chronological_replay | mfx_research | 277 | 27 | 105 | 8 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.option_b_v2_exit_touch_audit | mfx_research | 321 | 56 | 147 | 3 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p022_policy_casebook | mfx_research | 349 | 24 | 123 | 0 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p024_structure_event_gate | mfx_research | 345 | 37 | 84 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p025_mock_cloud_journal | mfx_research | 536 | 19 | 34 | 1 | IMPROVE | FILE_500_PLUS |
| mfx_research.p026_docs_cas_readiness | mfx_research | 255 | 21 | 59 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p027_signal_source_audit | mfx_research | 375 | 39 | 185 | 4 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p028e_fxb9_design_overlay | mfx_research | 365 | 26 | 153 | 1 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p030_approved_nonentry_design | mfx_research | 366 | 42 | 226 | 10 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE, HIGH_FAN_IN |
| mfx_research.p031_sim_22_zone_router | mfx_research | 256 | 23 | 98 | 4 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p032_synthetic_ohlc_bridge | mfx_research | 234 | 41 | 108 | 3 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p033_asof_sim_replay | mfx_research | 392 | 118 | 124 | 1 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p034_sim_adversarial_review | mfx_research | 492 | 34 | 149 | 3 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p035_owner_proposal_intake | mfx_research | 307 | 16 | 79 | 40 | KEEP | HIGH_FAN_IN |
| mfx_research.p043_remaining_entry_source_gaps | mfx_research | 298 | 63 | 138 | 9 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p044_sim_range_rejection | mfx_research | 296 | 58 | 143 | 10 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE, HIGH_FAN_IN |
| mfx_research.p152_sim_signal_risk_vertical_slice | mfx_research | 205 | 39 | 89 | 2 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p174_active_d1_epoch_reader | mfx_research | 273 | 48 | 97 | 2 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p177_real_source_b2s2_readiness | mfx_research | 236 | 67 | 137 | 4 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p178_b2s2_36_owner_review_queue | mfx_research | 326 | 65 | 107 | 0 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p182_f2_directional_mirror | mfx_research | 216 | 13 | 39 | 1 | KEEP | none |
| mfx_research.p184_paired_f2_owner_review | mfx_research | 228 | 35 | 87 | 2 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p187_b2s2_six_tf_signal_only_gate | mfx_research | 215 | 41 | 79 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p188_b2s2_numeric_owner_review_candidates | mfx_research | 282 | 18 | 84 | 2 | KEEP | none |
| mfx_research.p189_b2s2_executable_ohlc_mirror | mfx_research | 261 | 23 | 75 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p193_owner_nov18_active_d1_reader | mfx_research | 140 | 36 | 76 | 2 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p206_b2s2_external_decision_contract | mfx_research | 207 | 37 | 69 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p211_private_revised_six_tf | mfx_research | 130 | 38 | 70 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p213_purged_sim_fold | mfx_research | 145 | 15 | 56 | 2 | KEEP | none |
| mfx_research.p214_sim_htf_invalidation | mfx_research | 144 | 31 | 71 | 3 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p215_sim_structural_tp1 | mfx_research | 149 | 31 | 76 | 3 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p216_structural_sim_fold | mfx_research | 155 | 21 | 60 | 3 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p217_conditional_sim_outcomes | mfx_research | 161 | 18 | 45 | 1 | KEEP | none |
| mfx_research.p218_sim_monitoring_lifecycle | mfx_research | 185 | 20 | 53 | 2 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p219_m5_archive_time_prefixes | mfx_research | 180 | 23 | 79 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p220_private_observed_six_tf | mfx_research | 521 | 50 | 101 | 1 | IMPROVE | FILE_500_PLUS, FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p227_pretrigger_h1 | mfx_research | 148 | 27 | 68 | 5 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p228_pretrigger_native | mfx_research | 155 | 38 | 90 | 4 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p229_pretrigger_m15 | mfx_research | 177 | 27 | 80 | 3 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p230_private_boundary_path | mfx_research | 146 | 34 | 54 | 2 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p231_private_trigger_identity | mfx_research | 133 | 30 | 52 | 4 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p232_delayed_middle_pairs | mfx_research | 928 | 80 | 181 | 1 | IMPROVE | FILE_500_PLUS, FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.p237_private_setup_context_identity | mfx_research | 92 | 26 | 61 | 2 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p249_b2s2_sim_profile | mfx_research | 108 | 11 | 35 | 4 | KEEP | none |
| mfx_research.p250_shared_sim_mirror | mfx_research | 130 | 16 | 73 | 0 | KEEP | none |
| mfx_research.p251_shared_structural_fold | mfx_research | 66 | 5 | 13 | 1 | KEEP | none |
| mfx_research.p252_shared_sim_lifecycle | mfx_research | 139 | 7 | 14 | 1 | KEEP | none |
| mfx_research.p253_massive_bbo_schema_sim | mfx_research | 79 | 13 | 20 | 0 | KEEP | none |
| mfx_research.p254_d1_research_vintage | mfx_research | 50 | 14 | 30 | 3 | KEEP | none |
| mfx_research.p255_shared_cost_stress | mfx_research | 147 | 18 | 48 | 0 | KEEP | none |
| mfx_research.p256_ema_watch | mfx_research | 95 | 17 | 22 | 6 | KEEP | none |
| mfx_research.p257_previous_session_watch | mfx_research | 57 | 10 | 24 | 2 | KEEP | none |
| mfx_research.p258_session_reclaim_reject | mfx_research | 37 | 3 | 17 | 1 | KEEP | none |
| mfx_research.p259_early_bos | mfx_research | 50 | 12 | 27 | 1 | KEEP | none |
| mfx_research.p260_adr_session_gate | mfx_research | 55 | 20 | 33 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p262_shared_research_observations | mfx_research | 113 | 7 | 39 | 0 | KEEP | none |
| mfx_research.p263_private_ema_watch | mfx_research | 249 | 24 | 64 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p277_civil_day_research | mfx_research | 114 | 29 | 65 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p278_d1_vintage_research | mfx_research | 196 | 18 | 71 | 1 | KEEP | none |
| mfx_research.p381_remaining_entry_owner_review | mfx_research | 262 | 6 | 17 | 0 | KEEP | none |
| mfx_research.p392_sim_range_stage_research | mfx_research | 332 | 11 | 26 | 3 | KEEP | none |
| mfx_research.p403_sim_first_pivot_research | mfx_research | 377 | 11 | 24 | 3 | KEEP | none |
| mfx_research.p416_sim_break_retest_research | mfx_research | 451 | 11 | 25 | 4 | KEEP | none |
| mfx_research.p429_sim_compression_research | mfx_research | 618 | 9 | 21 | 3 | IMPROVE | FILE_500_PLUS |
| mfx_research.p443_sim_momentum_research | mfx_research | 642 | 11 | 20 | 3 | IMPROVE | FILE_500_PLUS |
| mfx_research.p456_sim_false_break_research | mfx_research | 609 | 13 | 25 | 2 | IMPROVE | FILE_500_PLUS |
| mfx_research.p471_sim_major_reversal_research | mfx_research | 714 | 9 | 19 | 6 | IMPROVE | FILE_500_PLUS |
| mfx_research.p485_sim_countertrend_watch | mfx_research | 342 | 8 | 22 | 3 | KEEP | none |
| mfx_research.p495_sim_position_protection | mfx_research | 436 | 12 | 24 | 3 | KEEP | none |
| mfx_research.p506_sim_exhaustion_protection | mfx_research | 419 | 11 | 22 | 2 | KEEP | none |
| mfx_research.p517_sim_family_composition | mfx_research | 230 | 3 | 6 | 1 | KEEP | none |
| mfx_research.p527_sim_catalog_suite | mfx_research | 494 | 17 | 49 | 22 | KEEP | HIGH_FAN_IN |
| mfx_research.p537_sim_catalog_history | mfx_research | 179 | 21 | 57 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.p547_sim_common_event | mfx_research | 326 | 14 | 30 | 8 | KEEP | none |
| mfx_research.p557_sim_event_windows | mfx_research | 240 | 11 | 24 | 9 | KEEP | none |
| mfx_research.p567_sim_event_adapters | mfx_research | 266 | 13 | 22 | 8 | KEEP | none |
| mfx_research.p577_derived_event_history | mfx_research | 255 | 10 | 14 | 6 | KEEP | none |
| mfx_research.p587_sim_event_aggregation | mfx_research | 260 | 9 | 16 | 2 | KEEP | none |
| mfx_research.p597_sim_coherent_event | mfx_research | 225 | 8 | 15 | 2 | KEEP | none |
| mfx_research.p607_sim_m5_source | mfx_research | 316 | 13 | 19 | 14 | KEEP | HIGH_FAN_IN |
| mfx_research.p617_sim_auto_parent_plan | mfx_research | 256 | 6 | 13 | 2 | KEEP | none |
| mfx_research.p627_sim_m5_archive_replay | mfx_research | 238 | 8 | 15 | 6 | KEEP | none |
| mfx_research.p637_sim_rolling_recipe_schedule | mfx_research | 310 | 8 | 23 | 11 | KEEP | HIGH_FAN_IN |
| mfx_research.p647_sim_rolling_schedule_plan | mfx_research | 281 | 12 | 22 | 10 | KEEP | HIGH_FAN_IN |
| mfx_research.p657_sim_forward_observations | mfx_research | 385 | 9 | 26 | 1 | KEEP | none |
| mfx_research.p667_sim_multi_horizon_study | mfx_research | 759 | 14 | 27 | 1 | IMPROVE | FILE_500_PLUS |
| mfx_research.p687_sim_walk_forward | mfx_research | 391 | 15 | 28 | 7 | KEEP | none |
| mfx_research.p697_sim_walk_validation_report | mfx_research | 443 | 17 | 39 | 6 | KEEP | none |
| mfx_research.p707_sim_fixed_holdout | mfx_research | 209 | 6 | 23 | 5 | KEEP | none |
| mfx_research.p717_sim_holdout_comparison | mfx_research | 292 | 10 | 16 | 4 | KEEP | none |
| mfx_research.p727_sim_fold_sensitivity | mfx_research | 252 | 12 | 23 | 1 | KEEP | none |
| mfx_research.p737_sim_mid_magnitude | mfx_research | 251 | 12 | 19 | 2 | KEEP | none |
| mfx_research.p747_sim_cross_label_overlap | mfx_research | 296 | 7 | 17 | 1 | KEEP | none |
| mfx_research.p757_sim_integrated_validation | mfx_research | 250 | 6 | 17 | 2 | KEEP | none |
| mfx_research.p767_sim_validation_artifact | mfx_research | 136 | 9 | 20 | 4 | KEEP | none |
| mfx_research.p777_sim_validation_transition | mfx_research | 134 | 4 | 17 | 1 | KEEP | none |
| mfx_research.p787_sim_validation_key_transition | mfx_research | 172 | 7 | 16 | 3 | KEEP | none |
| mfx_research.p797_sim_validation_cohort_transition | mfx_research | 162 | 7 | 18 | 1 | KEEP | none |
| mfx_research.p807_sim_validation_bundle | mfx_research | 116 | 9 | 18 | 2 | KEEP | none |
| mfx_research.p817_sim_validation_review | mfx_research | 170 | 6 | 25 | 0 | KEEP | none |
| mfx_research.p827_sim_validation_series | mfx_research | 171 | 12 | 27 | 1 | KEEP | none |
| mfx_research.p837_sim_holdout_extension | mfx_research | 161 | 8 | 20 | 1 | KEEP | none |
| mfx_research.p847_sim_holdout_maturity | mfx_research | 193 | 10 | 22 | 3 | KEEP | none |
| mfx_research.p857_sim_holdout_progress | mfx_research | 199 | 14 | 28 | 1 | KEEP | none |
| mfx_research.p867_sim_holdout_observation_age | mfx_research | 181 | 9 | 19 | 1 | KEEP | none |
| mfx_research.p877_sim_holdout_deadline_bounds | mfx_research | 188 | 11 | 19 | 0 | KEEP | none |
| mfx_research.pullback_pilot | mfx_research | 221 | 23 | 91 | 8 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.sealed_multibar_private_features | mfx_research | 289 | 28 | 93 | 10 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE, HIGH_FAN_IN |
| mfx_research.sealed_private_m15_microbreak | mfx_research | 196 | 33 | 62 | 5 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.sealed_private_m15_prefix_replay | mfx_research | 153 | 29 | 75 | 1 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.sealed_private_pivot_sensitivity | mfx_research | 237 | 53 | 87 | 9 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.shared_b2s2_decision | mfx_research | 52 | 18 | 32 | 2 | KEEP | none |
| mfx_research.shared_b2s2_geometry | mfx_research | 38 | 7 | 14 | 5 | KEEP | none |
| mfx_research.shared_h1_features | mfx_research | 47 | 6 | 12 | 8 | KEEP | none |
| mfx_research.shared_pivot_selection | mfx_research | 24 | 8 | 15 | 9 | KEEP | none |
| mfx_research.shared_pivot_trend | mfx_research | 21 | 7 | 11 | 5 | KEEP | none |
| mfx_research.signal_only_six_tf_response | mfx_research | 290 | 93 | 117 | 4 | IMPROVE | FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.six_tf_private_candle_geometry | mfx_research | 237 | 25 | 56 | 0 | IMPROVE | HIGH_BRANCH_SCORE |
| mfx_research.six_tf_readonly_context | mfx_research | 303 | 33 | 82 | 20 | IMPROVE | HIGH_BRANCH_SCORE, HIGH_FAN_IN |
| mfx_research.six_tf_sealed_archive_consumer | mfx_research | 601 | 96 | 303 | 6 | IMPROVE | FILE_500_PLUS, FUNCTION_90_PLUS, HIGH_BRANCH_SCORE |
| mfx_research.source_parameter_review | mfx_research | 203 | 18 | 80 | 8 | KEEP | none |
| mfx_research.unified_modes | mfx_research | 20 | 3 | 10 | 16 | KEEP | HIGH_FAN_IN |
| mfx_research.zone_catalog_gate | mfx_research | 160 | 12 | 55 | 0 | KEEP | none |

## Review gates
Any proposed change must freeze current fixture behavior, assess direct
and transitive consumers, test corrupt/stale/source-boundary paths,
and demonstrate a scoped rollback. An unchanged module can be kept.
No market provider rights, live cache, release or OOS are certified.
