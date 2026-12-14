"""Hermetic regressions for live D1 evidence, no IO."""
from datetime import timedelta
from unittest import TestCase
from unittest.mock import Mock, patch
from dataclasses import replace

from mfx_research.p219_m5_archive_time_prefixes import ObservedObjectTime
from test_mfx_p278_d1_vintage_research import BASE, H, row, snap
from tools import mfx_p890_d1_live_evidence as live


class LiveD1Tests(TestCase):
    def test_p890_binds_metadata_and_rejects_drift(self):
        a = snap(BASE, (row(18),))
        pair = ("id-1", ObservedObjectTime("a", BASE+H, BASE+H))
        meta = Mock(return_value=(pair,))
        with patch.object(live, "audit_snapshot_records", return_value=(("a", a),)):
            self.assertEqual(live.read_history(None, original=None, now=BASE+H,
                                              metadata=meta), ((BASE+H, a),))
            meta.side_effect = [(pair,), ()]
            with self.assertRaisesRegex(ValueError, "P890_METADATA_DRIFT"):
                live.read_history(None, original=None, now=BASE+H, metadata=meta)
            meta.side_effect = None
            meta.return_value = ()
            with self.assertRaises(ValueError):
                live.read_history(None, original=None, now=BASE+H, metadata=meta)

    def test_p891_late_older_object_never_becomes_active(self):
        a = snap(BASE, (row(18),))
        b = snap(BASE+H, (row(18), row(19)))
        hist = ((BASE+2*H, a), (BASE+H, b))
        self.assertEqual(live.active_history(hist, cutoff=BASE+2*H),
                         ((BASE+H, b),))
        self.assertEqual(live.availability(hist, cutoff=BASE+2*H),
                         {"visible_objects": 2, "active_transitions": 1,
                          "visible_objects_never_active": 1})
        self.assertEqual(live.active_history(hist, cutoff=BASE), ())

    def test_p892_exposure_includes_unchanged_rows(self):
        a = snap(BASE, (row(18), row(19)))
        b = snap(BASE+H, (row(18, high="12"), row(19)))
        out = live.age_exposure(((BASE, a), (BASE+H, b)))
        self.assertEqual(sum(out["overlap_exposures_by_age_bin"]), 2)
        self.assertEqual(sum(out["changed_overlaps_by_age_bin"]), 1)
        self.assertEqual(out["overlap_exposures_by_age_bin"][-1], 2)

    def test_p893_delay_ignores_future_files(self):
        a = snap(BASE, (row(18),))
        b = snap(BASE+H, (row(18),))
        h = ((BASE+H, a), (BASE+3*H, b))
        out = live.archive_delay(h, cutoff=BASE+2*H)
        self.assertEqual(out["visible_delay_samples"], 1)
        self.assertEqual(out["maximum_seconds"], 3600)
        self.assertEqual(out["delayed_at_least_one_hour"], 1)
        self.assertIsNone(live.archive_delay(h, cutoff=BASE)["maximum_seconds"])

    def test_p894_reinstatement_is_not_a_new_label(self):
        a = snap(BASE, (row(18), row(19)))
        b = snap(BASE+H, (row(18),))
        c = snap(BASE+2*H, (row(18), row(19), row(20)))
        out = live.label_continuity(((BASE, a), (BASE+H, b), (BASE+2*H, c)))
        self.assertEqual(out["removal_events"], 1)
        self.assertEqual(out["reinstatement_events"], 1)
        self.assertEqual(out["previously_seen_labels_missing_in_latest"], 0)

    def test_p895_reversion_and_new_variant_distinct(self):
        a = snap(BASE, (row(18),))
        b = snap(BASE+H, (row(18, high="12"),))
        c = snap(BASE+2*H, (row(18),))
        out = live.variant_churn(((BASE, a), (BASE+H, b), (BASE+2*H, c)))
        self.assertEqual(out, {"labels_with_multiple_variants": 1,
                              "labels_changed_more_than_once": 1,
                              "return_to_previously_observed_variant_events": 1,
                              "distinct_label_variant_pairs": 2})

    def test_p896_missing_row_resets_observed_followup(self):
        a = snap(BASE, (row(18), row(19)))
        b = snap(BASE+H, (row(18),))
        c = snap(BASE+2*H, (row(18), row(19)))
        out = live.stable_followup(((BASE, a), (BASE+H, b), (BASE+2*H, c)))
        self.assertEqual(out["latest_labels_without_unchanged_followup"], 1)
        self.assertEqual(out["latest_labels_with_unchanged_followup"], 1)
        self.assertEqual(out["maximum_observed_followup_seconds"], 7200)
        self.assertEqual(out["minimum_positive_followup_seconds"], 7200)

    def test_p897_terminal_row_can_supply_right_confirmation(self):
        rows = (row(18), row(19, high="12"), row(20, low="8"),
                row(21, high="13"), row(22, low="7"), row(23))
        out = live.terminal_sensitivity(((BASE, snap(BASE, rows)),))
        self.assertEqual(out["one_one_full_capacity"], 1)
        self.assertEqual(out["one_one_without_terminal_capacity"], 0)
        self.assertEqual(out["one_one_capacity_lost"], 1)
        self.assertFalse(out["terminal_exclusion_policy_selected"])

    def test_p898_gaps_and_weekends_not_market_calendar(self):
        a = snap(BASE, (row(19), row(21), row(23)))
        out = live.calendar_coverage(((BASE, a),))
        self.assertEqual(out["observed_rows"], 3)
        self.assertEqual(out["civil_date_span"], 5)
        self.assertEqual(out["missing_civil_dates"], 2)
        self.assertEqual(out["missing_weekday_dates"], 1)
        self.assertEqual(out["observed_weekend_dates"], 1)
        self.assertFalse(out["market_session_calendar_verified"])

    def test_p899_reconciled_redacted_output_and_empty_history(self):
        import json
        a = snap(BASE, (row(18), row(19)))
        b = snap(BASE+H, (row(18, high="12"), row(19)))
        result = live.current_evidence(((BASE, a), (BASE+H, b)), cutoff=BASE+H)
        self.assertEqual(result["native_vintage_research"]["changed_overlap_rows"], 1)
        self.assertFalse(result["source_admission"])
        self.assertFalse(result["historical_oos_qualified"])
        self.assertNotIn("2026-11-18", json.dumps(result))
        self.assertNotIn(a.rows[0].sha256(), json.dumps(result))
        self.assertEqual(live.current_evidence((), cutoff=BASE)["availability"]["visible_objects"], 0)
        with patch.object(live, "age_exposure", return_value={
            "overlap_exposures_by_age_bin": [0]*6, "changed_overlaps_by_age_bin": [0]*6,
        }):
            with self.assertRaisesRegex(ValueError, "P899_INDEPENDENT"):
                live.current_evidence(((BASE, a), (BASE+H, b)), cutoff=BASE+H)

    def test_p899_existing_p210_entrypoint_uses_get_only_evidence(self):
        from pathlib import Path
        from tools import audit_mfx_p209_d1_private_cache as p210
        text = Path(p210.__file__).read_text(encoding="utf-8")
        self.assertIn("history = read_history(", text)
        self.assertIn("receipt[\"p899_live_d1_evidence\"] = current_evidence(", text)
        self.assertIn("GetOnlyDriveSession(_session(auth))", text)
        self.assertIn('_metadata(session, "revised_d1_times")', text)


class P1147Tests(TestCase):
    def test_p1147_revision_after_unchanged_witness_and_censored_removal(self):
        a = snap(BASE, (row(18), row(19)))
        b = snap(BASE+H, (row(18), row(19)))
        c = snap(BASE+2*H, (row(18, high="12"),))
        d = snap(BASE+3*H, (row(18), row(19)))
        out = live.revision_episode_followup(
            ((BASE, a), (BASE+H, b), (BASE+2*H, c), (BASE+3*H, d)))
        self.assertEqual(out["episodes_started"], 5)
        self.assertEqual(out["unchanged_overlap_witnesses"], 2)
        self.assertEqual(out["outcomes"]["revised"],
                         {"episodes": 2, "with_unchanged_followup": 1,
                          "maximum_observed_unchanged_seconds": 3600})
        self.assertEqual(out["outcomes"]["removed"],
                         {"episodes": 1, "with_unchanged_followup": 1,
                          "maximum_observed_unchanged_seconds": 3600})
        self.assertEqual(out["outcomes"]["last_visible"],
                         {"episodes": 2, "with_unchanged_followup": 0,
                          "maximum_observed_unchanged_seconds": 0})
        self.assertTrue(out["removal_and_last_visible_are_censored"])
        self.assertFalse(out["maturity_policy_selected"])

    def test_p1147_asof_ignores_future_and_redacts_variant_identity(self):
        import json
        a = snap(BASE, (row(18),))
        b = snap(BASE+H, (row(18, high="12"),))
        hist = ((BASE, a), (BASE+2*H, b))
        out = live.current_evidence(hist, cutoff=BASE+H)["revision_episode_followup"]
        self.assertEqual(out["outcomes"]["revised"]["episodes"], 0)
        self.assertEqual(out["outcomes"]["last_visible"]["episodes"], 1)
        self.assertEqual(out["outcomes"]["last_visible"]["maximum_observed_unchanged_seconds"], 0)
        self.assertNotIn(a.rows[0].sha256(), json.dumps(out))
        self.assertNotIn("2026-11-18", json.dumps(out))
        self.assertFalse(out["source_admission"])
        empty = live.revision_episode_followup(())
        self.assertEqual(empty["episodes_started"], 0)
        self.assertIsNone(empty["outcomes"]["last_visible"]["maximum_observed_unchanged_seconds"])

    def test_p1147_nonincreasing_clock_denied_and_reconciliation_guard(self):
        a = snap(BASE, (row(18),))
        with self.assertRaisesRegex(ValueError, "P1147_EPISODE_CLOCK"):
            live.revision_episode_followup(((BASE, a), (BASE, a)))
        out = live.revision_episode_followup(((BASE, a),))
        out["outcomes"]["revised"]["episodes"] = 1
        with patch.object(live, "revision_episode_followup", return_value=out):
            with self.assertRaisesRegex(ValueError, "P899_INDEPENDENT"):
                live.current_evidence(((BASE, a),), cutoff=BASE)
