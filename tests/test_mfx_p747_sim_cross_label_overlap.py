"""Exact synthetic cohort overlap tests."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import unittest

from mfx_research import p747_sim_cross_label_overlap as overlap
from mfx_research.p697_sim_walk_validation_report import SimValidationCohort, SimValidationEvent
from mfx_research.p717_sim_holdout_comparison import SimComparisonCohortSupport, SimSignedFraction

LONG = "ENTRY_LONG_CANDIDATE"
SHORT = "ENTRY_SHORT_CANDIDATE"
A, B, C = (overlap.SimOverlapLabel("B4", LONG), overlap.SimOverlapLabel("S4", SHORT),
           overlap.SimOverlapLabel("B6", LONG))
CLOCK = datetime(2026, 1, 1, tzinfo=timezone.utc)
EVENTS = tuple(SimValidationEvent(0, identity, CLOCK + timedelta(minutes=minute), "VALIDATION")
               for identity, minute in (("a", 0), ("b", 5), ("c", 20)))
COHORTS = (SimValidationCohort(0, A.label, A.role, ("a", "c"), (), ("a",), ("c",)),
           SimValidationCohort(0, B.label, B.role, ("a", "b"), (), ("b",), ("a",)))


def _fixture():
    return overlap._members(EVENTS, COHORTS)


class TestCrossLabelOverlap(unittest.TestCase):
    def test_p747_membership_preserves_complete_and_unresolved_labels_per_event(self):
        rows = _fixture()
        self.assertEqual(len(rows), 4)
        self.assertEqual(sum(r.complete for r in rows), 2)
        for events in (EVENTS[:1], EVENTS + EVENTS[:1]):
            with self.assertRaises(ValueError):
                overlap._members(events, COHORTS)
        with self.assertRaises(ValueError):
            overlap._members(EVENTS, (replace(COHORTS[0], role="WATCH_ONLY"),))

    def test_p748_unique_event_census_deduplicates_labels_without_selecting_a_winner(self):
        rows = _fixture()
        events = overlap._opportunities(rows)
        self.assertEqual(len(events), 3)
        self.assertEqual(events[0].selected_labels, (A, B))
        self.assertEqual(events[0].complete_labels, (A,))
        with self.assertRaises(ValueError):
            overlap._opportunities(rows + rows[:1])

    def test_p749_full_pair_inventory_includes_absent_entry_labels(self):
        support = tuple(SimComparisonCohortSupport(r.label, r.role, (1, 3), None, None)
                        for r in (A, B, C))
        labels = overlap._label_inventory(support)
        self.assertEqual(len(overlap._pair_inventory(labels)), 3)
        self.assertIn((A, C), overlap._pair_inventory(labels))
        with self.assertRaises(ValueError):
            overlap._label_inventory(support + (replace(support[0], role=SHORT),))

    def test_p750_pair_overlap_keeps_distinct_selected_and_complete_denominators(self):
        rows = overlap._pair_overlap((A, B, C), _fixture())
        ab = next(r for r in rows if (r.left, r.right) == (A, B))
        self.assertEqual((ab.shared_selected, ab.union_selected, ab.shared_complete,
                          ab.union_complete), (1, 3, 0, 2))
        self.assertEqual(ab.selected_jaccard, SimSignedFraction(1, 3))
        self.assertEqual(ab.complete_jaccard, SimSignedFraction(0, 1))
        empty, = overlap._pair_overlap((A, B), ())
        self.assertIsNone(empty.selected_jaccard)
        with self.assertRaises(ValueError):
            overlap._pair_overlap((A, B), _fixture() + _fixture()[:1])

    def test_p751_role_collisions_distinguish_opposing_selection_and_completed_support(self):
        a, b, c = overlap._role_collisions(overlap._opportunities(_fixture()))
        self.assertEqual((a.selected_role, a.complete_role), ("OPPOSING", "LONG_ONLY"))
        self.assertEqual((b.selected_role, b.complete_role), ("SHORT_ONLY", "SHORT_ONLY"))
        self.assertEqual((c.selected_role, c.complete_role), ("LONG_ONLY", "NONE"))

    def test_p752_half_open_longest_horizon_components_join_transitive_overlap(self):
        rows = overlap._opportunities(_fixture())
        parts = overlap._components(rows, 2)
        self.assertEqual(tuple(c.event_ids for c in parts), (("a", "b"), ("c",)))
        self.assertEqual(parts[0].end, CLOCK + timedelta(minutes=15))
        self.assertEqual(len(overlap._components(rows, 1)), 3)
        with self.assertRaises(ValueError):
            overlap._components(rows, True)

    def test_p753_concentration_keeps_unique_events_distinct_from_label_samples(self):
        rows = overlap._opportunities(_fixture())
        components = overlap._components(rows, 2)
        counts = overlap._concentration(rows, components)
        self.assertEqual((counts.selected_members, counts.complete_members,
                          counts.unique_selected, counts.unique_complete), (4, 2, 3, 2))
        self.assertEqual((counts.multi_label_events, counts.opposing_selected_events,
                          counts.component_count, counts.largest_component), (1, 1, 2, 2))
        with self.assertRaises(ValueError):
            overlap._concentration(rows, components[:1])

    def test_p754_period_overlap_reconciles_each_label_with_frozen_joint_counts(self):
        rows = _fixture()
        support = (SimComparisonCohortSupport(A.label, A.role, (1, 3), (2, 1, 1), None),
                   SimComparisonCohortSupport(B.label, B.role, (1, 3), (2, 1, 1), None),
                   SimComparisonCohortSupport(C.label, C.role, (1, 3), None, None))
        overlap._reconcile_period(rows, support, False)
        overlap._reconcile_period((), support, True)
        for bad in (support[:1], (replace(support[0], development_counts=(2, 2, 0)), *support[1:])):
            with self.assertRaises(ValueError):
                overlap._reconcile_period(rows, bad, False)

    def test_p755_full_comparison_keeps_all_label_pairs_and_periods_separate(self):
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        from mfx_research.p717_sim_holdout_comparison import _compare_verified
        args = TestHoldoutComparison()._actual()
        comparison = _compare_verified(args[0], (1, 3))
        result = overlap.compute_cross_label_overlap(comparison, *args)
        self.assertEqual(result.comparison_sha256, comparison.receipt_sha256)
        self.assertEqual(result.longest_horizon, 3)
        self.assertEqual(len(result.development.pairs), len(result.holdout.pairs))
        self.assertFalse({r.event_id for r in result.development.opportunities} &
                         {r.event_id for r in result.holdout.opportunities})
        self.assertEqual(result.action, "NO_SIGNAL")
        self.assertFalse(result.market_oos_verified or result.parameter_selection_authorized)

    def test_p756_rebuild_rejects_missing_pairs_and_forged_authority(self):
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        from mfx_research.p717_sim_holdout_comparison import _compare_verified
        args = TestHoldoutComparison()._actual()
        comparison = _compare_verified(args[0], (1, 3))
        report = overlap._overlap_verified(comparison, args[0], 3)
        self.assertEqual(overlap.verify_cross_label_overlap(report, comparison, *args), report)
        bad = replace(report, holdout=replace(report.holdout, pairs=()))
        for candidate in (bad, replace(report, release_ready=True)):
            with self.assertRaisesRegex(ValueError, "P756_EXACT"):
                overlap.verify_cross_label_overlap(candidate, comparison, *args)
