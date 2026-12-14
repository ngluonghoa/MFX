"""P1155 fixed original H4 context isolates late D1 evidence."""
from datetime import timedelta
from unittest import TestCase
from unittest.mock import patch

from mfx_research.p228_pretrigger_native import PrivatePretriggerNative
from mfx_research.unified_modes import MfxMode
from test_mfx_p940_full_d1_joint import clocks
from test_mfx_p278_d1_vintage_research import BASE, row, snap
from test_mfx_p1144_option_b_ordinal_research import candidate
from tools.mfx_p1155_frozen_h4_agreement import frozen_h4_agreement


class P1155Tests(TestCase):
    def test_revised_d1_reverses_agreement_with_same_h4(self):
        a = candidate()
        t = BASE + timedelta(minutes=30)
        b = snap(t, (row(18), row(19, high="13"), row(20, low="8"),
                     row(21, high="12"), row(22, low="7"), row(23), row(24), row(25)))
        decision, end = clocks()[0]
        cutoff = end - timedelta(minutes=45)
        with patch("tools.mfx_p1155_frozen_h4_agreement.calculate_pretrigger_native",
                   return_value=PrivatePretriggerNative(
                       "PRETRIGGER_H4_DRAFT_STRUCTURE_COMPUTED",
                       "NO_PRETRIGGER_D1_VINTAGE", cutoff, h4_trend="UP")) as h4:
            r = frozen_h4_agreement(clocks(), (), ((BASE, a), (t, b)))
            h4.assert_called_once_with((), (), cutoff=cutoff, decision=decision)
        self.assertEqual(r["widths"]["1"]["full"]["ALIGNED_TO_OPPOSED"], 1)
        self.assertFalse(r["original_context_replaced"])

    def test_no_archive_or_late_native_does_not_grant_agreement(self):
        a = candidate()
        r = frozen_h4_agreement(clocks(), (), ((BASE, a),))
        self.assertEqual(r["widths"]["1"]["full"]["UNKNOWN_TO_UNKNOWN"], 1)
        self.assertEqual(sum(r["widths"]["1"]["full"].values()), 1)

    def test_authority_guard_and_production_denied(self):
        a = candidate()
        _, end = clocks()[0]
        with patch("tools.mfx_p1155_frozen_h4_agreement.calculate_pretrigger_native",
                   return_value=PrivatePretriggerNative(
                       "PRETRIGGER_H4_DRAFT_STRUCTURE_COMPUTED",
                       "NO_PRETRIGGER_D1_VINTAGE", end-timedelta(minutes=45),
                       h4_trend="UP", may_trade=True)):
            with self.assertRaisesRegex(ValueError, "AUTHORITY_DRIFT"):
                frozen_h4_agreement(clocks(), (), ((BASE, a),))
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            frozen_h4_agreement((), (), (), mode=MfxMode.PRODUCTION)
