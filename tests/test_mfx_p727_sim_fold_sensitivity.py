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
