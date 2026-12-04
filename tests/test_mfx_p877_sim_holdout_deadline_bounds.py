"""Regression evidence for bounded synthetic elapsed-deadline ascertainment."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from mfx_research import p877_sim_holdout_deadline_bounds as bounds
from mfx_research.unified_modes import MfxMode


class TestDeadlineBounds(unittest.TestCase):
    def test_p877_requires_exact_positive_canonical_caller_horizons(self):
        self.assertEqual(bounds._horizons((1, 300000000)), (1, 300000000))
        for bad in ((), [1], (True,), (0,), (-1,), (1.0,), (1, 1),
                    (2, 1), tuple(range(1, 10)), (2**63,)):
            with self.assertRaisesRegex(ValueError, "P877"):
                bounds._horizons(bad)
