"""P1159 same-setup paired side counts without directional release."""
import json
from unittest import TestCase

from mfx_research.p230_private_boundary_path import PrivateBoundaryReceipt, PrivateSetupBoundary
from mfx_research.unified_modes import MfxMode
from test_mfx_p1145_private_buffer_research import BASE, path
from tools.mfx_p1159_paired_side_census import paired_side_census


class P1159Tests(TestCase):
    def test_asymmetric_side_pair_is_one_setup_and_redacted(self):
        a = PrivateBoundaryReceipt(BASE, (
            PrivateSetupBoundary("B2", path("-0.00005"), None),
            PrivateSetupBoundary("S2", path(None), path(None)),
        ))
        r = paired_side_census((a,))
        self.assertEqual(r["profiles"]["0"]["INVALIDATED_AND_INTACT_OBSERVED_GRID"], 1)
        self.assertEqual(r["profiles"]["0.00005"]["INTACT_OBSERVED_GRID_AND_UNKNOWN"], 1)
        self.assertEqual(sum(r["profiles"]["0"].values()), 1)
        self.assertNotIn('"B2"', json.dumps(r))
        self.assertNotIn('"S2"', json.dumps(r))

    def test_duplicate_and_production_fail_closed(self):
        a = PrivateBoundaryReceipt(BASE, (
            PrivateSetupBoundary("B2", None, None), PrivateSetupBoundary("S2", None, None)))
        with self.assertRaisesRegex(ValueError, "DISTINCT_SETUP_CLOCKS"):
            paired_side_census((a, a))
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            paired_side_census((), mode=MfxMode.PRODUCTION)
        self.assertEqual(paired_side_census(())["setups"], 0)
