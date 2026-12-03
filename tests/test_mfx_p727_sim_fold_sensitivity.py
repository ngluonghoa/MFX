"""Regression fixtures for exhaustive fixed-holdout fold-deletion sensitivity."""
from dataclasses import replace
import unittest

from mfx_research import p727_sim_fold_sensitivity as sensitivity
from mfx_research.p697_sim_walk_validation_report import SimValidationFoldCount, _pool_counts
from mfx_research.p717_sim_holdout_comparison import (
    SimComparisonKey, SimSignedFraction, _support_rows,
)

LONG = "ENTRY_LONG_CANDIDATE"
KEY = SimComparisonKey("B4", LONG, 3)


def _fixture():
    rows = (SimValidationFoldCount(0, "B4", LONG, 3, 3, 2, 1, 2, 0, 0),
            SimValidationFoldCount(1, "B4", LONG, 3, 2, 2, 0, 0, 2, 0))
    holdout = _pool_counts((SimValidationFoldCount(0, "B4", LONG, 3, 2, 2, 0, 1, 1, 0),))
    return _support_rows((KEY,), _pool_counts(rows), holdout), rows


class TestFoldSensitivity(unittest.TestCase):
    def test_p727_exhaustive_inventory_includes_empty_folds_and_rejects_duplicates(self):
        self.assertEqual(sensitivity._inventory((KEY,), 3), ((KEY, 0), (KEY, 1), (KEY, 2)))
        for invalid in (0, True, 17):
            with self.assertRaises(ValueError):
                sensitivity._inventory((KEY,), invalid)
        with self.assertRaises(ValueError):
            sensitivity._inventory((KEY, KEY), 3)

    def test_p728_exact_fold_reconciliation_rejects_duplicate_forged_or_missing_rows(self):
        support, rows = _fixture()
        self.assertEqual(len(sensitivity._checked_fold_index(support, rows, 3)), 2)
        for bad in (rows[:1], rows + rows[:1], (replace(rows[0], matched=True), rows[1])):
            with self.assertRaises(ValueError):
                sensitivity._checked_fold_index(support, bad, 3)

    def test_p729_deletion_reaggregates_remaining_counts_without_inventing_absent_rows(self):
        support, rows = _fixture()
        deleted = sensitivity._deletion_support(support, rows, 3)
        self.assertEqual(deleted[0].comparison.development.selected, 2)
        self.assertEqual(deleted[1].comparison.development.selected, 3)
        self.assertFalse(deleted[2].omitted_present)
        self.assertEqual(deleted[2].comparison.development, support[0].development)
        single = _support_rows((KEY,), _pool_counts(rows[:1]), (support[0].holdout,))
        self.assertIsNone(sensitivity._deletion_support(single, rows[:1], 1)[0].comparison.development)

    def test_p730_each_omission_recomputes_exact_signed_matched_delta(self):
        support, rows = _fixture()
        deleted = sensitivity._deletion_support(support, rows, 3)
        self.assertEqual(tuple(r.matched_delta for r in sensitivity._deletion_deltas(deleted)),
                         (SimSignedFraction(1, 2), SimSignedFraction(-1, 2), SimSignedFraction(0, 1)))

    def test_p731_unresolved_bounds_recompute_after_each_omission(self):
        support, rows = _fixture()
        deleted = sensitivity._deletion_support(support, rows, 3)
        bounds = sensitivity._deletion_bounds(deleted)
        self.assertEqual(bounds[1].bounds.minimum, SimSignedFraction(-1, 2))
        self.assertEqual(bounds[1].bounds.maximum, SimSignedFraction(-1, 6))
        self.assertEqual(bounds[0].bounds.minimum, bounds[0].bounds.maximum)

    def test_p732_direction_transitions_keep_each_fold_and_fixed_holdout(self):
        support, rows = _fixture()
        deleted = sensitivity._deletion_support(support, rows, 3)
        result = sensitivity._deletion_directions(deleted)
        self.assertEqual(tuple(r.direction.development for r in result),
                         ("NEGATIVE_DOMINANT", "POSITIVE_DOMINANT", "TIED"))
        self.assertTrue(all(r.direction.holdout == "TIED" for r in result))

    def test_p733_envelope_requires_complete_census_and_retains_undefined(self):
        support, rows = _fixture()
        values = sensitivity._deletion_deltas(sensitivity._deletion_support(support, rows, 3))
        changed = values[:2] + (replace(values[2], matched_delta=None),)
        result, = sensitivity._envelopes(changed, (KEY,), 3)
        self.assertEqual((result.defined, result.undefined), (2, 1))
        self.assertEqual((result.minimum, result.maximum),
                         (SimSignedFraction(-1, 2), SimSignedFraction(1, 2)))
        with self.assertRaises(ValueError):
            sensitivity._envelopes(changed[:2], (KEY,), 3)

    def test_p734_sign_stability_distinguishes_sensitivity_and_loss_of_support(self):
        support, rows = _fixture()
        values = sensitivity._deletion_deltas(sensitivity._deletion_support(support, rows, 3))
        result, = sensitivity._stability(support, values, 3)
        self.assertEqual(result.status, "SIGN_SENSITIVE")
        self.assertEqual(result.sign_changed_folds, (0, 1))
        missing = (replace(values[0], matched_delta=None),) + values[1:]
        result, = sensitivity._stability(support, missing, 3)
        self.assertEqual((result.status, result.support_lost_folds), ("INCOMPLETE_SUPPORT", (0,)))

    def test_p735_real_fixture_binds_all_deletion_cases_to_verified_fixed_holdout(self):
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        from mfx_research.p717_sim_holdout_comparison import _compare_verified
        args = TestHoldoutComparison()._actual()
        comparison = _compare_verified(args[0], (1, 3))
        report = sensitivity.compute_fold_sensitivity(comparison, *args)
        self.assertEqual(report.comparison_sha256, comparison.receipt_sha256)
        self.assertEqual(len(report.support), len(comparison.support) * len(args[-3].windows))
        self.assertTrue(all(r.comparison.holdout == next(s.holdout for s in comparison.support
                            if s.key == r.key) for r in report.support))
        self.assertEqual(report.action, "NO_SIGNAL")
        self.assertFalse(report.parameter_selection_authorized or report.market_oos_verified)

    def test_p736_rebuild_rejects_forged_sensitivity_receipt_and_authority(self):
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        from mfx_research.p717_sim_holdout_comparison import _compare_verified
        args = TestHoldoutComparison()._actual()
        comparison = _compare_verified(args[0], (1, 3))
        report = sensitivity._sensitivity_verified(comparison, args[0].development_report,
                                                    len(args[-3].windows))
        self.assertEqual(sensitivity.verify_fold_sensitivity(report, comparison, *args), report)
        with self.assertRaisesRegex(ValueError, "P736_EXACT"):
            sensitivity.verify_fold_sensitivity(replace(report, release_ready=True), comparison, *args)
