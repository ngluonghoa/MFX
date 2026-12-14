"""P1166 chronological sample custody is descriptive and never OOS."""
from dataclasses import replace
from datetime import timedelta
from unittest import TestCase

from mfx_research.unified_modes import MfxMode
from test_mfx_p940_full_d1_joint import clocks
from test_mfx_p1145_private_buffer_research import receipt, path
from tools.mfx_p1166_chronological_buffer_custody import chronological_buffer_custody


class P1166Tests(TestCase):
    def test_full_joint_and_capped_sample_by_fixed_clock_block(self):
        seq = clocks(48)
        chosen = tuple(range(16, 48))
        rows = tuple(replace(receipt(path(None), path(None)),
                             cutoff_utc=seq[i][1]-timedelta(minutes=45)) for i in chosen)
        r = chronological_buffer_custody(rows, seq, chosen)
        self.assertEqual(r["clock_blocks"], {"earlier": 32, "later": 16})
        self.assertEqual(r["cohorts"]["earlier"]["joint_setups"], 28)
        self.assertEqual(r["cohorts"]["earlier"]["sampled_setups"], 16)
        self.assertEqual(r["cohorts"]["earlier"]["excluded_setups"], 12)
        self.assertEqual(r["cohorts"]["later"]["profiles"]["0"]["INTACT_OBSERVED_GRID"], 32)
        self.assertFalse(r["historical_oos_qualified"])
        with self.assertRaisesRegex(ValueError, "DENOMINATOR"):
            chronological_buffer_custody(rows, seq, tuple(range(4, 36)))

    def test_empty_and_production_guard(self):
        self.assertEqual(chronological_buffer_custody((), (), ())["clock_blocks"],
                         {"earlier": 0, "later": 0})
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            chronological_buffer_custody((), (), (), mode=MfxMode.PRODUCTION)
