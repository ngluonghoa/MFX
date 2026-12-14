"""P1151 original/decision clock ordinal transitions and privacy."""
import json
from datetime import timedelta
from unittest import TestCase

from mfx_research.unified_modes import MfxMode
from test_mfx_p940_full_d1_joint import clocks
from test_mfx_p278_d1_vintage_research import BASE, row, snap
from test_mfx_p1144_option_b_ordinal_research import candidate
from tools.mfx_p1151_ordinal_clock_stability import ordinal_clock_stability


class P1151Tests(TestCase):
    def test_late_candidate_gains_direction_only_at_decision(self):
        a = candidate()
        result = ordinal_clock_stability(clocks(), ((BASE + timedelta(minutes=30), a),))
        self.assertEqual(result["widths"]["1"]["full"]["GAINED_DIRECTION"], 1)
        self.assertEqual(result["changed_vintage_setups"], 1)
        self.assertFalse(result["original_context_replaced"])
        self.assertNotIn(a.identity, json.dumps(result))
        self.assertNotIn('"UP"', json.dumps(result))

    def test_revision_reversal_and_short_latest_are_not_fallback(self):
        a = candidate()
        t = BASE + timedelta(minutes=30)
        b = snap(t, (row(18), row(19, high="13"), row(20, low="8"),
                     row(21, high="12"), row(22, low="7"), row(23), row(24), row(25)))
        history = ((BASE, a), (t, b))
        result = ordinal_clock_stability(clocks(), history)
        self.assertEqual(result["widths"]["1"]["changed_vintage"]["REVERSED_DIRECTION"], 1)
        short = snap(t, (row(25),))
        result = ordinal_clock_stability(clocks(), ((BASE, a), (t, short)))
        self.assertEqual(result["widths"]["1"]["full"]["LOST_DIRECTION"], 1)

    def test_stable_joint_denominator_empty_and_production_guard(self):
        a = candidate()
        result = ordinal_clock_stability(clocks(8), ((BASE, a),))
        self.assertEqual(result["widths"]["1"]["full"]["STABLE_DIRECTION"], 8)
        self.assertEqual(result["widths"]["1"]["joint"]["STABLE_DIRECTION"], 4)
        self.assertEqual(result["widths"]["2"]["full"]["NEITHER_DIRECTION"], 8)
        self.assertEqual(ordinal_clock_stability((), ())["setups"], 0)
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            ordinal_clock_stability((), (), mode=MfxMode.PRODUCTION)
