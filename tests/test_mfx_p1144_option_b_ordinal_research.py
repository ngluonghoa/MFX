"""P1144 Option B shared trend arithmetic on frozen private ordinal vintages."""
import json
from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch

from mfx_research.p228_pretrigger_native import PrivatePretriggerNative
from mfx_research.unified_modes import MfxMode
from test_mfx_p278_d1_vintage_research import BASE, row, snap
from test_mfx_p940_full_d1_joint import clocks
from tools.mfx_p1144_option_b_ordinal_research import (
    _ordinal_profile, observed_ordinal_trend_research,
)


def candidate(clock=BASE):
    return snap(clock, (
        row(18), row(19, high="12"), row(20, low="7"),
        row(21, high="13"), row(22, low="8"), row(23), row(24), row(25),
    ))


class P1144Tests(TestCase):
    def test_p1144_shared_ordinal_trend_capacity_is_not_qualification(self):
        a = candidate()
        self.assertEqual(_ordinal_profile(a, 1), (True, "UP"))
        self.assertEqual(_ordinal_profile(a, 2), (False, "UNKNOWN"))
        self.assertEqual(_ordinal_profile(None, 1), (False, "UNKNOWN"))
        mixed = snap(BASE, (row(18), row(19, high="12"), row(20, low="8"),
                            row(21, high="13"), row(22, low="7"), row(23), row(25)))
        self.assertEqual(_ordinal_profile(mixed, 1), (True, "UNKNOWN"))
        with self.assertRaisesRegex(ValueError, "WIDTH_REQUIRED"):
            _ordinal_profile(a, True)
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            observed_ordinal_trend_research((), (), (), mode=MfxMode.PRODUCTION)

    def test_p1144_original_clock_rejects_late_vintage_and_redacts_direction(self):
        a = candidate()
        decision, end = clocks()[0]
        cutoff = end - timedelta(minutes=45)
        with patch("tools.mfx_p1144_option_b_ordinal_research.calculate_pretrigger_native",
                   return_value=PrivatePretriggerNative(
                       "PRETRIGGER_H4_DRAFT_STRUCTURE_COMPUTED", "NO_PRETRIGGER_D1_VINTAGE",
                       cutoff, h4_trend="UP")) as h4:
            result = observed_ordinal_trend_research(clocks(), (), ((BASE, a),))
            self.assertEqual(result["widths"]["1"]["full"]["ALIGNED"], 1)
            self.assertEqual(result["widths"]["1"]["distinct_fresh_capacity_vintages"], 1)
            h4.assert_called_once_with((), (), cutoff=cutoff, decision=decision)
            late = observed_ordinal_trend_research(clocks(), (), ((cutoff+timedelta(seconds=1), a),))
            self.assertEqual(late["widths"]["1"]["full"]["NO_ORDINAL_CAPACITY"], 1)
            self.assertEqual(h4.call_count, 1)
        self.assertFalse(result["historical_oos_qualified"])
        self.assertFalse(result["parameter_selected"])
        self.assertEqual(result["action"], "NO_SIGNAL")
        self.assertNotIn(a.identity, json.dumps(result))
        self.assertNotIn('"UP"', json.dumps(result))
        self.assertNotIn('"DOWN"', json.dumps(result))

    def test_p1144_stale_capacity_not_fresh_and_h4_authority_guard(self):
        a = candidate()
        stale_clocks = tuple((d+timedelta(days=10), e+timedelta(days=10)) for d,e in clocks())
        with patch("tools.mfx_p1144_option_b_ordinal_research.calculate_pretrigger_native") as h4:
            result = observed_ordinal_trend_research(stale_clocks, (), ((BASE, a),))
            self.assertEqual(result["widths"]["1"]["full"]["NOT_FRESH"], 1)
            h4.assert_not_called()
        _, end = clocks()[0]
        with patch("tools.mfx_p1144_option_b_ordinal_research.calculate_pretrigger_native",
                   return_value=PrivatePretriggerNative(
                       "PRETRIGGER_H4_DRAFT_STRUCTURE_COMPUTED", "NO_PRETRIGGER_D1_VINTAGE",
                       end-timedelta(minutes=45), h4_trend="UP", may_trade=True)):
            with self.assertRaisesRegex(ValueError, "AUTHORITY_DRIFT"):
                observed_ordinal_trend_research(clocks(), (), ((BASE, a),))
