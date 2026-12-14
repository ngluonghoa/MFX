"""P1163 only original-clock alignment can enter matched-side evidence."""
from dataclasses import replace
from datetime import timedelta
from unittest import TestCase

from mfx_research.p228_pretrigger_native import PrivatePretriggerNative
from mfx_research.p230_private_boundary_path import PrivateBoundaryReceipt, PrivateSetupBoundary
from test_mfx_p940_full_d1_joint import clocks
from test_mfx_p278_d1_vintage_research import BASE
from test_mfx_p1144_option_b_ordinal_research import candidate
from test_mfx_p1145_private_buffer_research import path
from tools.mfx_p1163_aligned_boundary_evidence import aligned_boundary_evidence


class P1163Tests(TestCase):
    def test_matching_side_and_late_vintage_not_admitted(self):
        seq = clocks()
        cutoff = seq[0][1] - timedelta(minutes=45)
        ctx = PrivatePretriggerNative("PRETRIGGER_H4_DRAFT_STRUCTURE_COMPUTED",
                                      "NO_PRETRIGGER_D1_VINTAGE", cutoff, h4_trend="UP")
        boundary = PrivateBoundaryReceipt(cutoff, (
            PrivateSetupBoundary("B2", path("-0.00005"), path(None)),
            PrivateSetupBoundary("S2", path(None), path(None))))
        r = aligned_boundary_evidence((boundary,), seq, ((BASE, candidate()),), (0,), (ctx,))
        self.assertEqual(r["widths"]["1"]["aligned_setups"], 1)
        self.assertEqual(r["widths"]["1"]["profiles"]["0"]["matching"]["INVALIDATED"], 1)
        self.assertEqual(r["widths"]["1"]["profiles"]["0"]["opposite"]["INTACT_OBSERVED_GRID"], 1)
        late = aligned_boundary_evidence((boundary,), seq,
                                         ((BASE+timedelta(minutes=30), candidate()),), (0,), (ctx,))
        self.assertEqual(late["widths"]["1"]["aligned_setups"], 0)
        self.assertFalse(late["direction_released"])
        with self.assertRaisesRegex(ValueError, "AUTHORITY_DRIFT"):
            aligned_boundary_evidence((boundary,), seq, (), (0,), (replace(ctx, may_trade=True),))
