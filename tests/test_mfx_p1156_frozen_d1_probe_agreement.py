"""P1156 fixed D1 and separately observed H4 probe clocks."""
from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch

from mfx_research.unified_modes import MfxMode
from test_mfx_p940_full_d1_joint import clocks
from test_mfx_p278_d1_vintage_research import BASE
from test_mfx_p1144_option_b_ordinal_research import candidate
from tools.mfx_p1156_frozen_d1_probe_agreement import frozen_d1_probe_agreement


class P1156Tests(TestCase):
    def test_h4_probe_change_without_replacing_original_d1(self):
        a = candidate()
        decision, end = clocks()[0]
        with patch("tools.mfx_p1156_frozen_d1_probe_agreement._h4",
                   side_effect=("UNKNOWN", "UP", "DOWN")) as h4:
            r = frozen_d1_probe_agreement(clocks(), (), ((BASE, a),))
        self.assertEqual(r["widths"]["1"]["full"]["UNKNOWN_TO_ALIGNED_TO_OPPOSED"], 1)
        self.assertEqual([c.args[1] for c in h4.call_args_list],
                         [end-timedelta(minutes=m) for m in (45, 30, 15)])
        self.assertTrue(all(c.args[2] == decision for c in h4.call_args_list))
        self.assertFalse(r["original_context_replaced"])

    def test_late_d1_never_used_at_probes(self):
        a = candidate()
        with patch("tools.mfx_p1156_frozen_d1_probe_agreement._h4") as h4:
            r = frozen_d1_probe_agreement(clocks(), (), ((BASE+timedelta(minutes=30), a),))
            h4.assert_not_called()
        self.assertEqual(r["widths"]["1"]["full"]["UNKNOWN_TO_UNKNOWN_TO_UNKNOWN"], 1)

    def test_empty_and_production_denied(self):
        self.assertEqual(frozen_d1_probe_agreement((), (), ())["setups"], 0)
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            frozen_d1_probe_agreement((), (), (), mode=MfxMode.PRODUCTION)
