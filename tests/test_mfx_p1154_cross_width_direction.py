"""P1154 paired width direction cross-tab and causal redaction."""
import json
from datetime import timedelta
from unittest import TestCase

from mfx_research.unified_modes import MfxMode
from test_mfx_p940_full_d1_joint import clocks
from test_mfx_p278_d1_vintage_research import BASE
from test_mfx_p1144_option_b_ordinal_research import candidate
from tools.mfx_p1154_cross_width_direction import _agreement, cross_width_direction


class P1154Tests(TestCase):
    def test_complete_agreement_partition(self):
        self.assertEqual(_agreement("UP", "DOWN"), "BOTH_DISAGREE")
        self.assertEqual(_agreement("DOWN", "DOWN"), "BOTH_AGREE")
        self.assertEqual(_agreement("UNKNOWN", "UP"), "TWO_TWO_ONLY")
        self.assertEqual(_agreement("DOWN", "UNKNOWN"), "ONE_ONE_ONLY")
        self.assertEqual(_agreement("UNKNOWN", "UNKNOWN"), "NEITHER_DIRECTION")

    def test_actual_one_width_direction_and_joint_denominator(self):
        a = candidate()
        r = cross_width_direction(clocks(8), ((BASE, a),))
        self.assertEqual(r["full"]["ONE_ONE_ONLY"], 8)
        self.assertEqual(r["joint"]["ONE_ONE_ONLY"], 4)
        self.assertEqual(sum(r["full"].values()), 8)
        self.assertEqual(sum(r["joint"].values()), 4)
        self.assertFalse(r["width_selected"])
        self.assertNotIn(a.identity, json.dumps(r))
        self.assertNotIn('"UP"', json.dumps(r))

    def test_late_vintage_never_backfilled_and_production_denied(self):
        a = candidate()
        r = cross_width_direction(clocks(), ((BASE+timedelta(minutes=30), a),))
        self.assertEqual(r["full"]["NEITHER_DIRECTION"], 1)
        self.assertEqual(cross_width_direction((), ())["setups"], 0)
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            cross_width_direction((), (), mode=MfxMode.PRODUCTION)
