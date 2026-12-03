"""Matched synthetic displacement regression fixtures."""
from dataclasses import replace
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
import unittest

from mfx_research import p737_sim_mid_magnitude as magnitude
from mfx_research.p697_sim_walk_validation_report import (
    SimValidationCohort, SimValidationLabel, SimValidationPooledCount,
)
from mfx_research.p717_sim_holdout_comparison import SimComparisonKey, SimSignedFraction

LONG = "ENTRY_LONG_CANDIDATE"
KEY = SimComparisonKey("B4", LONG, 1)
CLOCK = datetime(2026, 1, 1, tzinfo=timezone.utc)
COHORT = SimValidationCohort(0, "B4", LONG, ("a", "b", "c"), (), ("a", "b"), ("c",))
LABELS = tuple(SimValidationLabel(0, eid, CLOCK, "B4", LONG, "OBSERVED", "VALIDATION",
                                 (Decimal(value),)) for eid, value in (("a", "0.3"), ("b", "-0.1")))
COUNT = SimValidationPooledCount("B4", LONG, 1, 3, 2, 1, 1, 1, 0, 1)


class TestMidMagnitude(unittest.TestCase):
    def test_p737_cohort_membership_conserves_selected_complete_and_unresolved(self):
        self.assertEqual(magnitude._cohort_index((COHORT,))[(0, "B4", LONG)], COHORT)
        for rows in ((COHORT, COHORT), (replace(COHORT, complete=("a", "a")),),
                     (replace(COHORT, unresolved=("b", "c")),)):
            with self.assertRaises(ValueError):
                magnitude._cohort_index(rows)

    def test_p738_samples_only_jointly_complete_members_with_exact_decimal_values(self):
        rows = magnitude._samples((COHORT,), LABELS, (1,))
        self.assertEqual(tuple(r.event_id for r in rows), ("a", "b"))
        self.assertEqual(tuple(r.displacement for r in rows),
                         (SimSignedFraction(3, 10), SimSignedFraction(-1, 10)))
        for labels in (LABELS[:1], LABELS + LABELS[:1],
                       (replace(LABELS[0], signed_mid=(None,)), LABELS[1])):
            with self.assertRaises(ValueError):
                magnitude._samples((COHORT,), labels, (1,))

    def test_p739_sample_census_matches_all_reported_directions_and_fold_support(self):
        rows = magnitude._samples((COHORT,), LABELS, (1,))
        self.assertEqual(magnitude._checked_values(KEY, rows, COUNT),
                         (Fraction(3, 10), Fraction(-1, 10)))
        for count in (None, replace(COUNT, positive=2), replace(COUNT, supported_folds=2)):
            with self.assertRaises(ValueError):
                magnitude._checked_values(KEY, rows, count)
        with self.assertRaises(ValueError):
            magnitude._checked_values(KEY, rows + rows[:1], COUNT)

    def test_p740_pooled_mean_is_exact_and_empty_is_not_zero(self):
        self.assertEqual(magnitude._mean((Fraction(1, 3), Fraction(-1, 5))),
                         SimSignedFraction(1, 15))
        self.assertIsNone(magnitude._mean(()))

    def test_p741_median_handles_even_odd_and_missing_samples(self):
        self.assertEqual(magnitude._median((Fraction(9), Fraction(-1), Fraction(2))),
                         SimSignedFraction(2, 1))
        self.assertEqual(magnitude._median((Fraction(2), Fraction(-1))), SimSignedFraction(1, 2))
        self.assertIsNone(magnitude._median(()))

    def test_p742_empirical_lower_tail_keeps_exact_range_and_declared_count(self):
        tail = magnitude._empirical_tail(tuple(Fraction(v) for v in (5, 1, -7, -3, 8)))
        self.assertEqual((tail.minimum, tail.maximum, tail.lower_quartile_count,
                          tail.lower_quartile_mean),
                         (SimSignedFraction(-7, 1), SimSignedFraction(8, 1), 2,
                          SimSignedFraction(-5, 1)))
        self.assertIsNone(magnitude._empirical_tail(()))

    def test_p743_equal_fold_mean_does_not_weight_large_folds_more(self):
        rows = magnitude._samples((COHORT,), LABELS, (1,))
        extra = replace(rows[0], fold_index=1, displacement=SimSignedFraction(1, 1))
        folds = magnitude._fold_magnitude(KEY, rows + (extra,))
        self.assertEqual(tuple(r.matched for r in folds), (2, 1))
        self.assertEqual(magnitude._equal_fold_mean(folds), SimSignedFraction(11, 20))
        self.assertNotEqual(magnitude._mean(tuple(magnitude._value(r) for r in rows + (extra,))),
                            magnitude._equal_fold_mean(folds))

    def test_p744_period_magnitude_deltas_are_missing_aware_and_key_bound(self):
        rows = magnitude._samples((COHORT,), LABELS, (1,))
        old = magnitude._period_magnitude(KEY, rows, COUNT)
        changed = (replace(rows[0], displacement=SimSignedFraction(7, 10)), rows[1])
        new = magnitude._period_magnitude(KEY, changed, COUNT)
        result = magnitude._compare_periods(old, new)
        self.assertEqual((result.mean_delta, result.median_delta),
                         (SimSignedFraction(1, 5), SimSignedFraction(1, 5)))
        absent = magnitude._period_magnitude(KEY, (), None)
        self.assertIsNone(magnitude._compare_periods(old, absent).mean_delta)
        with self.assertRaises(ValueError):
            magnitude._compare_periods(old, replace(new, key=replace(KEY, horizon=3)))

    def test_p745_verified_magnitude_uses_full_fixed_comparison_inventory(self):
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        from mfx_research.p717_sim_holdout_comparison import _compare_verified
        args = TestHoldoutComparison()._actual()
        comparison = _compare_verified(args[0], (1, 3))
        result = magnitude.compute_mid_magnitude(comparison, *args)
        self.assertEqual(result.comparison_sha256, comparison.receipt_sha256)
        self.assertEqual(tuple(r.key for r in result.comparisons),
                         tuple(r.key for r in comparison.support))
        self.assertEqual(result.action, "NO_SIGNAL")
        self.assertFalse(result.market_oos_verified or result.parameter_selection_authorized)

    def test_p746_independent_rebuild_rejects_forged_displacement_and_release_authority(self):
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        from mfx_research.p717_sim_holdout_comparison import _compare_verified
        args = TestHoldoutComparison()._actual()
        comparison = _compare_verified(args[0], (1, 3))
        report = magnitude._magnitude_verified(comparison, args[0], (1, 3))
        self.assertEqual(magnitude.verify_mid_magnitude(report, comparison, *args), report)
        for bad in (replace(report, release_ready=True), replace(report, comparisons=())):
            with self.assertRaisesRegex(ValueError, "P746_EXACT"):
                magnitude.verify_mid_magnitude(bad, comparison, *args)
