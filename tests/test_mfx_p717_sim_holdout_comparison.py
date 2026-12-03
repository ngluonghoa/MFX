"""Holdout comparison accounting on synthetic fixtures."""
from dataclasses import replace
import unittest

from mfx_research import p717_sim_holdout_comparison as comparison
from mfx_research.p697_sim_walk_validation_report import (
    SimValidationLabelCoverage, SimValidationPooledCount,
)

LONG = "ENTRY_LONG_CANDIDATE"
SHORT = "ENTRY_SHORT_CANDIDATE"


def _coverage(label="B4", role=LONG, total=5, present=4, observed=3):
    return SimValidationLabelCoverage(label, role, total, present, total-present, observed,
                                      (("VALIDATION", present),))


def _count(label="B4", role=LONG, horizon=3, selected=5, matched=3, positive=2, negative=1):
    return SimValidationPooledCount(label, role, horizon, selected, matched, selected-matched,
                                    positive, negative, matched-positive-negative, int(matched > 0))


class TestHoldoutComparison(unittest.TestCase):
    def test_p717_comparison_inventory_uses_full_entry_union_and_rejects_role_drift(self):
        a = (_coverage(), _coverage("W1", "WATCH_ONLY"))
        b = (_coverage("S4", SHORT),)
        keys = comparison._comparison_keys(a, b, (1, 3))
        self.assertEqual([(k.label, k.horizon) for k in keys],
                         [("B4", 1), ("B4", 3), ("S4", 1), ("S4", 3)])
        with self.assertRaisesRegex(ValueError, "P717_LABEL_ROLE"):
            comparison._comparison_keys(a, (_coverage("B4", SHORT),), (1, 3))
        with self.assertRaisesRegex(ValueError, "P717_EXACT"):
            comparison._comparison_keys(a, b, (3, 1))

    def test_p718_comparison_counts_refuse_duplicate_unknown_and_inconsistent_rows(self):
        key = comparison.SimComparisonKey("B4", LONG, 3)
        row = _count()
        self.assertEqual(comparison._count_index((row,), (key,)), {key: row})
        for invalid in ((row, row), (replace(row, horizon=7),),
                        (replace(row, unresolved=0),), (replace(row, matched=True),)):
            with self.assertRaisesRegex(ValueError, "P718_EXACT"):
                comparison._count_index(invalid, (key,))

    def test_p719_support_distinguishes_absent_empty_and_unresolved_from_matched(self):
        key = comparison.SimComparisonKey("B4", LONG, 3)
        row = _count()
        support, = comparison._support_rows((key,), (row,), ())
        self.assertEqual((support.development_status, support.holdout_status), ("MATCHED", "ABSENT"))
        empty = _count(selected=0, matched=0, positive=0, negative=0)
        pending = _count(selected=3, matched=0, positive=0, negative=0)
        support, = comparison._support_rows((key,), (empty,), (pending,))
        self.assertEqual((support.development_status, support.holdout_status), ("EMPTY", "UNRESOLVED_ONLY"))

    def test_p720_matched_delta_is_exact_signed_holdout_minus_development(self):
        key = comparison.SimComparisonKey("B4", LONG, 3)
        row = _count()
        new = _count(selected=4, matched=4, positive=1, negative=3)
        support, = comparison._support_rows((key,), (row,), (new,))
        self.assertEqual(comparison._matched_delta(support), comparison.SimSignedFraction(-5, 12))
        self.assertIsNone(comparison._matched_delta(replace(support, holdout=None)))

    def test_p721_delta_bounds_preserve_all_unresolved_and_are_not_confidence_intervals(self):
        key = comparison.SimComparisonKey("B4", LONG, 3)
        old = _count()
        new = _count(selected=4, matched=2, positive=0, negative=2)
        support, = comparison._support_rows((key,), (old,), (new,))
        bounds = comparison._delta_bounds(support)
        self.assertEqual(bounds.minimum, comparison.SimSignedFraction(-4, 5))
        self.assertEqual(bounds.maximum, comparison.SimSignedFraction(1, 10))
        self.assertIn("NOT_CONFIDENCE", bounds.interpretation)
        self.assertIsNone(comparison._delta_bounds(replace(support, development=None)))

    def test_p722_direction_transitions_distinguish_reversal_tie_and_missing_support(self):
        key = comparison.SimComparisonKey("B4", LONG, 3)
        old = _count()
        negative = _count(positive=0, negative=3)
        tied = _count(positive=1, negative=1)
        for other, expected in ((negative, "REVERSED"), (tied, "TIE_TRANSITION"),
                                (old, "UNCHANGED"), (None, "NOT_COMPARABLE")):
            support = comparison.SimComparisonSupport(key, old, other, "MATCHED", "UNKNOWN")
            self.assertEqual(comparison._direction_transition(support).transition, expected)

    def test_p723_coverage_conserves_census_and_includes_nonentry_missing_labels(self):
        old = (_coverage(), _coverage("W1", "WATCH_ONLY"))
        new = (_coverage(total=4, present=3, observed=1),)
        rows = comparison._coverage_comparison(old, new, 5, 4)
        self.assertEqual(rows[0].observed_fraction_delta, comparison.SimSignedFraction(-7, 20))
        self.assertEqual(rows[1].label, "W1")
        self.assertIsNone(rows[1].holdout)
        self.assertIsNone(rows[1].observed_fraction_delta)
        with self.assertRaisesRegex(ValueError, "P723_COVERAGE"):
            comparison._coverage_comparison((replace(old[0], absent=0),), new, 5, 4)

    def test_p724_joint_support_rejects_partial_or_drifting_horizon_cohort_denominators(self):
        keys = tuple(comparison.SimComparisonKey("B4", LONG, h) for h in (1, 3))
        a, b = _count(horizon=1), _count()
        rows = comparison._support_rows(keys, (a, b), ())
        joint, = comparison._joint_support(rows)
        self.assertEqual(joint.development_counts, (5, 3, 2))
        self.assertIsNone(joint.holdout_counts)
        with self.assertRaisesRegex(ValueError, "P724_PARTIAL"):
            comparison._joint_support(comparison._support_rows(keys, (a,), ()))
        with self.assertRaisesRegex(ValueError, "P724_JOINT"):
            comparison._joint_support(comparison._support_rows(
                keys, (a, _count(selected=6)), ()))

    def _actual(self):
        from test_mfx_p707_sim_fixed_holdout import TestFixedHoldout
        from mfx_research import p707_sim_fixed_holdout as holdout
        fixture = TestFixedHoldout()
        w, report, study, args, design = fixture._development()
        freeze = holdout.seal_holdout_freeze(w, report, study, *args, design)
        later, inputs = fixture._later_inputs(freeze, args)
        evidence = holdout.compute_holdout_evidence(freeze, w, report, study, *args, design, later, inputs)
        return (evidence, freeze, w, report, study, *args, design, later, inputs)

    def test_p725_actual_comparison_rebuild_binds_separated_periods_and_all_labels(self):
        args = self._actual()
        result = comparison.compute_holdout_comparison(*args)
        self.assertEqual(len(result.coverage), 22)
        self.assertEqual(len(result.support), 32)
        self.assertEqual(result.evidence_sha256, args[0].receipt_sha256)
        self.assertFalse(result.market_oos_verified or result.parameter_selection_authorized)
        self.assertEqual(result.action, "NO_SIGNAL")

    def test_p726_exact_comparison_verification_rejects_forged_parameter_selection(self):
        args = self._actual()
        candidate = comparison._compare_verified(args[0], (1, 3))
        self.assertEqual(comparison.verify_holdout_comparison(candidate, *args), candidate)
        with self.assertRaisesRegex(ValueError, "P726_EXACT"):
            comparison.verify_holdout_comparison(
                replace(candidate, parameter_selection_authorized=True), *args)
