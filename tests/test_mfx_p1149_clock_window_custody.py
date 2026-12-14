"""P1149 archive-hour dependency custody; no market values or fit."""
import json
from unittest import TestCase

from mfx_research.unified_modes import MfxMode
from test_mfx_p940_full_d1_joint import clocks
from tools.mfx_p1149_clock_window_custody import clock_window_custody


class P1149Tests(TestCase):
    def test_regular_boundary_exact_shared_hours(self):
        result = clock_window_custody(clocks(12))
        self.assertEqual(result["joint_setups"], 8)
        self.assertEqual(result["calibration_joint_setups"], 4)
        self.assertEqual(result["evaluation_joint_setups"], 4)
        self.assertEqual(result["shared_hours"], 4)
        self.assertEqual(result["shared_precursor_hours"], 3)
        self.assertEqual(result["calibration_decision_evaluation_precursor_hours"], 4)
        self.assertEqual(result["shared_decision_hours"], 0)
        self.assertEqual(result["calibration_setups_with_shared_hours"], 4)
        self.assertEqual(result["evaluation_setups_with_shared_hours"], 4)
        self.assertFalse(result["purge_policy_selected"])
        self.assertNotIn("2026-", json.dumps(result))

    def test_gap_and_catchup_not_backfilled_or_split(self):
        seq = clocks(12)
        gap = clock_window_custody(seq[:5] + seq[6:])
        self.assertEqual(gap["joint_setups"], 3)
        catchup = seq[:7] + ((seq[8][0], seq[7][1]),) + seq[8:]
        result = clock_window_custody(catchup)
        self.assertEqual(result["decision_clock_blocks"], 11)
        self.assertEqual(result["calibration_clock_blocks"], 7)
        self.assertEqual(result["shared_decision_hours"], 0)
        self.assertEqual(result["joint_setups"],
                         result["calibration_joint_setups"] + result["evaluation_joint_setups"])
        self.assertFalse(result["historical_oos_qualified"])

    def test_empty_and_production_rejected(self):
        result = clock_window_custody(())
        self.assertEqual(result["shared_hours"], 0)
        self.assertEqual(result["joint_setups"], 0)
        self.assertFalse(result["may_trade"])
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            clock_window_custody((), mode=MfxMode.PRODUCTION)
