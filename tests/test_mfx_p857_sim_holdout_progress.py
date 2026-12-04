"""Synthetic nested cutoff progress accounting; no market claims."""
from dataclasses import replace
from datetime import timedelta
from types import SimpleNamespace as ns
import unittest
from unittest.mock import patch

from mfx_research import p857_sim_holdout_progress as progress
from mfx_research.unified_modes import MfxMode


class TestHoldoutProgress(unittest.TestCase):
    def test_p857_stock_preserves_left_censoring_and_rejects_impossible_paths(self):
        paths = {"a": (0, 0), "b": (0, 2), "c": (1, None)}
        self.assertEqual([progress._stock(paths, i, 3) for i in range(3)], [
            {"selected": 2, "complete": 1, "pending": 1},
            {"selected": 3, "complete": 1, "pending": 2},
            {"selected": 3, "complete": 2, "pending": 1}])
        for bad in ({"a": (1, 0)}, {"a": (0, 3)}, {"a": (True, None)}):
            with self.assertRaisesRegex(ValueError, "P857"):
                progress._stock(bad, 0, 3)

