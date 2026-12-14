"""P1161 no-anchor and zero-observation cases remain distinct."""
from unittest import TestCase

from mfx_research.unified_modes import MfxMode
from test_mfx_p1145_private_buffer_research import path, receipt
from tools.mfx_p1161_boundary_grid_custody import boundary_grid_custody


class P1161Tests(TestCase):
    def test_empty_complete_not_same_as_missing_anchor(self):
        r = boundary_grid_custody((receipt(None, path(None)),))
        self.assertEqual(r["profiles"]["0"]["h1"]["NO_ANCHOR"], 2)
        self.assertEqual(r["profiles"]["0"]["h4"]["EMPTY_COMPLETE"], 2)
        self.assertFalse(r["empty_grid_implies_price_observation"])

    def test_incomplete_breach_and_strict_buffer(self):
        r = boundary_grid_custody((receipt(path("-0.00005", False), path("-0.00005")),))
        self.assertEqual(r["profiles"]["0"]["h1"]["BREACH_INCOMPLETE"], 2)
        self.assertEqual(r["profiles"]["0"]["h4"]["BREACH_COMPLETE"], 2)
        self.assertEqual(r["profiles"]["0.00005"]["h1"]["INCOMPLETE_NO_BREACH"], 2)
        self.assertEqual(r["profiles"]["0.00005"]["h4"]["OBSERVED_COMPLETE"], 2)
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            boundary_grid_custody((), mode=MfxMode.PRODUCTION)
