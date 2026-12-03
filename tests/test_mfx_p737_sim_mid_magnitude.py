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
