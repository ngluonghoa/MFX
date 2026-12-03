"""Integrated SIM validation regression; no market or parameter authority."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
import unittest

from mfx_research import p757_sim_integrated_validation as integrated
from mfx_research.p717_sim_holdout_comparison import SimComparisonKey, SimSignedFraction

LONG = "ENTRY_LONG_CANDIDATE"
KEY = SimComparisonKey("B4", LONG, 1)


class TestIntegratedValidation(unittest.TestCase):
    def test_p757_aligned_evidence_inventory_refuses_missing_reordered_or_foreign_reports(self):
        row = SimpleNamespace(key=KEY)
        comparison = SimpleNamespace(receipt_sha256="same", support=(row,))
        sensitivity = SimpleNamespace(comparison_sha256="same", envelopes=(row,), stability=(row,))
        magnitude = SimpleNamespace(comparison_sha256="same", comparisons=(row,))
        overlap = SimpleNamespace(comparison_sha256="same")
        self.assertEqual(integrated._aligned_keys(comparison, sensitivity, magnitude, overlap), (KEY,))
        for bad in (SimpleNamespace(comparison_sha256="foreign", comparisons=(row,)),
                    SimpleNamespace(comparison_sha256="same", comparisons=())):
            with self.assertRaises(ValueError):
                integrated._aligned_keys(comparison, sensitivity, bad, overlap)
        with self.assertRaises(ValueError):
            integrated._require_inventory((KEY, KEY), ())

    def test_p758_cross_report_complete_samples_match_all_horizons_and_member_ids(self):
        from test_mfx_p737_sim_mid_magnitude import COHORT, LABELS
        from mfx_research.p737_sim_mid_magnitude import _samples
        from mfx_research.p747_sim_cross_label_overlap import SimOverlapLabel, SimOverlapMember
        rows = _samples((COHORT,), LABELS, (1,))
        members = tuple(SimOverlapMember(SimOverlapLabel("B4", LONG), 0, i, LABELS[0].decision,
                                         i in COHORT.complete) for i in COHORT.selected)
        period = SimpleNamespace(members=members)
        integrated._match_members(rows, period, (1,))
        for bad in (rows[:1], rows + rows[:1], (replace(rows[0], event_id="x"), rows[1])):
            with self.assertRaises(ValueError):
                integrated._match_members(bad, period, (1,))

    def test_p759_label_component_exposure_distinguishes_selected_and_complete_members(self):
        from test_mfx_p747_sim_cross_label_overlap import A, _fixture
        from mfx_research.p747_sim_cross_label_overlap import _opportunities, _components
        members = _fixture()
        period = SimpleNamespace(members=members, components=_components(_opportunities(members), 2))
        row = integrated._component_exposure(A, period)
        self.assertEqual((row.selected, row.complete, row.shared_component_selected,
                          row.shared_component_complete, row.components_touched), (2, 1, 1, 1, 2))

    def test_p760_per_label_collision_exposure_does_not_conflate_selected_and_complete(self):
        from test_mfx_p747_sim_cross_label_overlap import A, B, _fixture
        from mfx_research.p747_sim_cross_label_overlap import _opportunities
        period = SimpleNamespace(opportunities=_opportunities(_fixture()))
        for label in (A, B):
            row = integrated._collision_exposure(label, period)
            self.assertEqual((row.multi_label_selected, row.multi_label_complete,
                              row.opposing_selected, row.opposing_complete), (1, 0, 1, 0))

    def test_p761_frequency_and_magnitude_delta_signs_are_reported_without_ranking(self):
        positive, negative, zero = (SimSignedFraction(n, 1) for n in (1, -1, 0))
        for left, right, status in ((positive, negative, "OPPOSITE_SIGNS"),
                                    (positive, positive, "SAME_SIGN"),
                                    (zero, positive, "ZERO_VERSUS_NONZERO"),
                                    (None, negative, "UNSUPPORTED")):
            self.assertEqual(integrated._metric_relation(left, right), status)

    def test_p762_missing_support_and_unresolved_and_deletion_caveats_remain_visible(self):
        from mfx_research.p717_sim_holdout_comparison import SimComparisonSupport
        from mfx_research.p727_sim_fold_sensitivity import SimFoldDeletionStability
        from test_mfx_p737_sim_mid_magnitude import COUNT
        support = SimComparisonSupport(KEY, COUNT, None, "MATCHED", "ABSENT")
        stability = SimFoldDeletionStability(KEY, None, (0,), (), "INCOMPLETE_SUPPORT")
        self.assertEqual(integrated._support_caveats(support, stability),
                         ("DEVELOPMENT_HAS_UNRESOLVED", "HOLDOUT_ABSENT",
                          "DELETION_INCOMPLETE_SUPPORT"))

    def test_p763_join_refuses_count_drift_and_inconsistent_frequency_delta(self):
        from mfx_research.p717_sim_holdout_comparison import SimComparisonSupport, SimComparisonDirection
        from mfx_research.p727_sim_fold_sensitivity import SimFoldDeletionEnvelope, SimFoldDeletionStability
        from mfx_research.p737_sim_mid_magnitude import _period_magnitude, _compare_periods
        absent = _period_magnitude(KEY, (), None)
        support = SimComparisonSupport(KEY, None, None, "ABSENT", "ABSENT")
        comparison = SimpleNamespace(support=(support,), matched_deltas=(None,),
                                     unresolved_delta_bounds=(None,),
                                     directions=(SimComparisonDirection(KEY, "UNSUPPORTED",
                                                                        "UNSUPPORTED", "NOT_COMPARABLE"),))
        stable = SimFoldDeletionStability(KEY, None, (), (), "BASELINE_UNSUPPORTED")
        sensitivity = SimpleNamespace(envelopes=(SimFoldDeletionEnvelope(KEY, 0, 1, None, None),),
                                      stability=(stable,))
        mag = SimpleNamespace(comparisons=(_compare_periods(absent, absent),))
        row, = integrated._integrated_rows(comparison, sensitivity, mag)
        self.assertEqual(row.frequency_mean_relation, "UNSUPPORTED")
        sensitivity.stability = (replace(stable, full_delta=SimSignedFraction(0, 1)),)
        with self.assertRaises(ValueError):
            integrated._integrated_rows(comparison, sensitivity, mag)

    def test_p764_label_rows_reconcile_component_counts_with_joint_support(self):
        from test_mfx_p747_sim_cross_label_overlap import A, B, _fixture
        from mfx_research.p747_sim_cross_label_overlap import _opportunities, _components
        from mfx_research.p717_sim_holdout_comparison import SimComparisonCohortSupport
        members = _fixture()
        events = _opportunities(members)
        old = SimpleNamespace(members=members, opportunities=events, components=_components(events, 2))
        empty = SimpleNamespace(members=(), opportunities=(), components=())
        overlap = SimpleNamespace(development=old, holdout=empty)
        support = tuple(SimComparisonCohortSupport(r.label, r.role, (1, 3), (2, 1, 1), None)
                        for r in (A, B))
        comparison = SimpleNamespace(joint_support=support)
        rows = integrated._label_rows(comparison, overlap)
        self.assertEqual(tuple(r.label for r in rows), (A, B))
        self.assertEqual(rows[0].holdout_components.selected, 0)
        comparison.joint_support = (replace(support[0], development_counts=(2, 2, 0)), support[1])
        with self.assertRaises(ValueError):
            integrated._label_rows(comparison, overlap)

    def test_p765_single_verified_build_retains_full_key_and_label_evidence(self):
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        args = TestHoldoutComparison()._actual()
        report = integrated.compute_integrated_validation(*args)
        self.assertEqual(report.evidence_sha256, args[0].receipt_sha256)
        self.assertEqual(len(report.key_rows), 32)
        self.assertEqual(len(report.label_rows), 16)
        self.assertEqual(report.action, "NO_SIGNAL")
        self.assertFalse(report.market_oos_verified or report.parameter_selection_authorized)

    def test_p766_integrated_rebuild_rejects_filtered_evidence_and_forged_release(self):
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        args = TestHoldoutComparison()._actual()
        report = integrated.compute_integrated_validation(*args)
        self.assertEqual(integrated.verify_integrated_validation(report, *args), report)
        for candidate in (replace(report, key_rows=report.key_rows[:-1]),
                          replace(report, release_ready=True)):
            with self.assertRaisesRegex(ValueError, "P766_EXACT"):
                integrated.verify_integrated_validation(candidate, *args)
