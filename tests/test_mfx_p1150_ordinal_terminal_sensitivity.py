"""P1150 counterfactual terminal-row sensitivity, original clock and redaction."""
import json
from datetime import timedelta
from unittest import TestCase

from mfx_research.unified_modes import MfxMode
from test_mfx_p278_d1_vintage_research import BASE, row, snap
from test_mfx_p940_full_d1_joint import clocks
from test_mfx_p1144_option_b_ordinal_research import candidate
from tools.mfx_p1150_ordinal_terminal_sensitivity import ordinal_terminal_sensitivity


class P1150Tests(TestCase):
    def test_terminal_removal_loses_capacity_without_replacing_vintage(self):
        vintage = snap(BASE, (row(18), row(19, high="12"), row(20, low="8"),
                              row(21, high="13"), row(22, low="7"), row(25)))
        result = ordinal_terminal_sensitivity(clocks(), ((BASE, vintage),))
        self.assertEqual(result["widths"]["1"]["full"]["CAPACITY_LOST"], 1)
        self.assertEqual(result["widths"]["2"]["full"]["FULL_NO_CAPACITY"], 1)
        self.assertFalse(result["original_context_replaced"])
        self.assertFalse(result["terminal_exclusion_policy_selected"])

    def test_stable_direction_joint_denominator_and_redaction(self):
        seq = clocks(8)
        vintage = candidate()
        result = ordinal_terminal_sensitivity(seq, ((BASE, vintage),))
        self.assertEqual(result["widths"]["1"]["full"]["DIRECTION_STABLE"], 8)
        self.assertEqual(result["widths"]["1"]["joint"]["DIRECTION_STABLE"], 4)
        for width in result["widths"].values():
            self.assertEqual(sum(width["full"].values()), 8)
            self.assertEqual(sum(width["joint"].values()), 4)
        self.assertNotIn(vintage.identity, json.dumps(result))
        self.assertNotIn('"UP"', json.dumps(result))
        self.assertNotIn('"DOWN"', json.dumps(result))

    def test_later_upload_not_backfilled_empty_and_production_denied(self):
        vintage = candidate()
        later = BASE + timedelta(minutes=30)
        result = ordinal_terminal_sensitivity(clocks(), ((later, vintage),))
        self.assertEqual(result["widths"]["1"]["full"]["NOT_FRESH"], 1)
        self.assertEqual(ordinal_terminal_sensitivity((), ())["setups"], 0)
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            ordinal_terminal_sensitivity((), (), mode=MfxMode.PRODUCTION)
