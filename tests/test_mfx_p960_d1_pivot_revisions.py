"""Hermetic D1 setup-weighted structural/revision attribution."""
from unittest import TestCase
from test_mfx_p278_d1_vintage_research import BASE, row, snap
from test_mfx_p940_full_d1_joint import clocks


class D1PivotRevisionTests(TestCase):
    def test_p960_missing_and_short_sides_are_disjoint(self):
        from tools.mfx_p960_d1_pivot_revisions import setup_side_deficit
        a = snap(BASE, (row(23), row(24, high="13"), row(25)))
        result = setup_side_deficit(clocks(), ((BASE, a),))
        self.assertEqual(result["states"], {"HISTORY_INSUFFICIENT|BOTH_SHORT": 1})
        self.assertEqual(setup_side_deficit(clocks(), ())["states"], {"NO_ARCHIVE|NO_INPUT": 1})
        self.assertFalse(result["d1_trend_qualified"])

    def test_p961_six_rows_are_necessary_not_sufficient(self):
        from tools.mfx_p960_d1_pivot_revisions import row_capacity_bound
        short = snap(BASE, tuple(row(i) for i in range(21, 26)))
        flat = snap(BASE, tuple(row(i) for i in range(20, 26)))
        self.assertEqual(row_capacity_bound(clocks(), ((BASE, short),))["counts"],
                         {"below_minimum": 1})
        self.assertEqual(row_capacity_bound(clocks(), ((BASE, flat),))["counts"],
                         {"enough_rows_but_scarce": 1})

    def test_p962_same_geometry_not_independent_across_repeated_setups(self):
        from tools.mfx_p960_d1_pivot_revisions import input_repetition
        a = snap(BASE, (row(24), row(25)))
        result = input_repetition(clocks(3), ((BASE, a),))
        self.assertEqual((result["visible_setups"], result["distinct_row_inputs"],
                          result["distinct_pivot_geometries"], result["repeated_geometry_exposures"]),
                         (3, 1, 1, 2))
        self.assertFalse(result["independent_samples_inferred"])

    def test_p963_terminal_is_witness_not_a_confirmed_pivot(self):
        from tools.mfx_p960_d1_pivot_revisions import terminal_witness_dependency
        a = snap(BASE, (row(23), row(24, high="13"), row(25)))
        result = terminal_witness_dependency(clocks(), ((BASE, a),))
        self.assertEqual((result["pivot_exposures"], result["terminal_dependent_pivots"],
                          result["older_only_pivots"]), (1, 1, 0))
        self.assertFalse(result["terminal_stability_assumed"])

    def test_p964_same_pivot_identity_with_changed_witness_is_not_a_new_pivot(self):
        from datetime import timedelta
        from tools.mfx_p960_d1_pivot_revisions import pivot_transition_exposure
        a = snap(BASE, (row(23), row(24, high="13"), row(25)))
        b = snap(BASE + timedelta(minutes=30), (row(23), row(24, high="14"), row(25)))
        result = pivot_transition_exposure(clocks(), ((BASE, a), (b.observed, b)))
        self.assertEqual((result["retained"], result["changed_retained_witness"],
                          result["gained"], result["lost"]), (1, 1, 0, 0))
        self.assertFalse(result["original_setup_reclassified"])

    def test_p965_open_close_edit_not_a_pivot_geometry_revision(self):
        from dataclasses import replace
        from datetime import timedelta
        from tools.mfx_p960_d1_pivot_revisions import revision_geometry_exposure
        a = snap(BASE, (row(23), row(24), row(25)))
        b = snap(BASE + timedelta(minutes=30),
                 (a.rows[0], replace(a.rows[1], close="10.5"), row(25, high="12")))
        result = revision_geometry_exposure(clocks(), ((BASE, a), (b.observed, b)))
        self.assertEqual((result["changed"], result["geometry_changed"],
                          result["nongeometry_changed"], result["terminal_geometry_changed"]),
                         (2, 1, 1, 1))

    def test_p966_terminal_only_counterfactual_never_selects_a_source(self):
        from datetime import timedelta
        from tools.mfx_p960_d1_pivot_revisions import terminal_geometry_sensitivity
        a = snap(BASE, (row(23), row(24, high="13"), row(25)))
        b = snap(BASE + timedelta(minutes=30), (row(23), row(24, high="13"), row(25, high="14")))
        result = terminal_geometry_sensitivity(clocks(), ((BASE, a), (b.observed, b)))
        self.assertEqual((result["terminal_geometry_changed"], result["hypothetical_gained"],
                          result["pivot_identity_sensitive"]), (1, 1, 1))
        self.assertFalse(result["counterfactual_source_selected"])

    def test_p967_archive_lag_and_setup_age_have_distinct_clocks(self):
        from datetime import timedelta
        from tools.mfx_p960_d1_pivot_revisions import setup_archive_clock_exposure
        a = snap(BASE - timedelta(hours=1), (row(25),))
        created = BASE + timedelta(minutes=5)
        result = setup_archive_clock_exposure(clocks(), ((created, a),))
        self.assertEqual((result["archive_lag_seconds_sum"], result["setup_since_archive_seconds_sum"]),
                         (3900, 600))
        self.assertFalse(result["publisher_first_known_verified"])

    def test_p968_later_capacity_is_not_original_setup_capacity(self):
        from datetime import timedelta
        from tools.mfx_p960_d1_pivot_revisions import decision_capacity_cohorts
        a = snap(BASE + timedelta(minutes=30),
                 (row(18), row(19, high="12"), row(20, low="8"),
                  row(21, high="13"), row(22, low="7"), row(23)))
        result = decision_capacity_cohorts(clocks(), ((a.observed, a),))
        self.assertEqual(result["full"]["decision_only"], 1)
        self.assertEqual(result["full"]["missing_original"], 1)
        self.assertFalse(result["original_setup_reclassified"])

    def test_p969_rooted_readonly_custody_and_baseline_reconciliation(self):
        import json
        from datetime import datetime, timedelta
        from pathlib import Path
        from unittest.mock import patch
        from mfx_cache.td_m5_codec import digest
        from mfx_research.p219_m5_archive_time_prefixes import ObservedObjectTime
        from test_a04_p66_readonly_m5_h4_live_parity import fixtures, NOW
        from tools.mfx_p960_d1_pivot_revisions import evidence, read_d1_pivot_revisions
        a = snap(BASE, (row(23), row(24, high="13"), row(25)))
        report = evidence(clocks(), ((BASE, a),))
        self.assertEqual(report["setups"], 1)
        self.assertEqual(report["witness_dependency"]["terminal_dependent_pivots"], 1)
        m5, _ = fixtures()
        metadata, bodies = {}, {}
        for bucket in ("manifest", "chunk"):
            entries = []
            for i, name in enumerate(m5.list_names(bucket)):
                body = m5.read(bucket, name)
                ident = f"{bucket}-{i}"
                bodies[ident] = body
                known = datetime.fromisoformat(body["hour_utc"]) + timedelta(hours=1, minutes=7)
                entries.append((ident, ObservedObjectTime(name, known, known)))
            metadata[f"m5_{bucket}s"] = tuple(entries)
        metadata["revised_d1_times"] = ()
        manifests = [m5.read("manifest", n) for n in m5.list_names("manifest")]
        pins = tuple((i, manifests[i-1]["hour_utc"], digest(manifests[i-1])) for i in (1, 4, 8))
        with patch("tools.mfx_private_observed_replay_drive._metadata",
                   side_effect=lambda session, key: metadata[key]), patch(
                   "tools.run_a04_p45_cloud_twelve_data_cache._drive_get",
                   side_effect=lambda session, ident: bodies[ident]), patch(
                   "tools.mfx_p940_full_d1_joint._original_root", return_value=("root", None)), patch(
                   "tools.mfx_p890_d1_live_evidence.audit_snapshot_records", return_value=()):
            live = read_d1_pivot_revisions(None, now=NOW, m5_pins=pins)
        self.assertEqual(live["side_deficit"]["states"], {"NO_ARCHIVE|NO_INPUT": 8})
        self.assertFalse(live["may_trade"])
        self.assertNotIn("manifest-0", json.dumps(live))
        with patch("tools.mfx_private_observed_replay_drive._metadata",
                   side_effect=lambda session, key: metadata[key]), patch(
                   "tools.run_a04_p45_cloud_twelve_data_cache._drive_get",
                   side_effect=lambda session, ident: bodies[ident]), patch(
                   "tools.mfx_p940_full_d1_joint._original_root",
                   side_effect=[("root", None), ("changed", None)]), patch(
                   "tools.mfx_p890_d1_live_evidence.audit_snapshot_records", return_value=()):
            with self.assertRaisesRegex(ValueError, "P969_LIVE_CUSTODY_CHANGED"):
                read_d1_pivot_revisions(None, now=NOW, m5_pins=pins)
        workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/mfx-p969-d1-pivot-revisions.yml").read_text()
        self.assertNotIn("\n  schedule:", workflow)
        self.assertNotIn("TWELVE_DATA_API_KEY", workflow)
        self.assertIn("queue: max", workflow)
