"""P1153 exact original-clock uninterrupted support witness regressions."""
from datetime import timedelta
from unittest import TestCase

from mfx_research.unified_modes import MfxMode
from test_mfx_p940_full_d1_joint import clocks
from test_mfx_p278_d1_vintage_research import BASE, H, row, snap
from test_mfx_p1144_option_b_ordinal_research import candidate
from tools.mfx_p1153_pivot_witness_followup import pivot_witness_followup


class P1153Tests(TestCase):
    def test_all_support_rows_require_prior_unchanged_witness(self):
        a = candidate(BASE - H)
        b = candidate(BASE)
        r = pivot_witness_followup(clocks(), ((BASE-H, a), (BASE, b)))
        self.assertEqual(r["widths"]["1"]["full"]["ALL_WITH_FOLLOWUP"], 1)
        self.assertEqual(r["widths"]["1"]["max_minimum_witness_seconds"], 3600)
        self.assertFalse(r["maturity_policy_selected"])

    def test_removed_row_resets_followup_and_future_does_not_backfill(self):
        a = candidate(BASE - 2 * H)
        b = snap(BASE-H, a.rows[1:])
        c = candidate(BASE)
        future = candidate(BASE + timedelta(minutes=30))
        hist = ((BASE-2*H, a), (BASE-H, b), (BASE, c),
                (future.observed, future))
        r = pivot_witness_followup(clocks(), hist)
        self.assertEqual(r["widths"]["1"]["full"]["PARTIAL_FOLLOWUP"], 1)
        self.assertEqual(r["widths"]["1"]["max_minimum_witness_seconds"], 0)

    def test_no_capacity_empty_and_production_denied(self):
        a = candidate()
        r = pivot_witness_followup(clocks(), ((BASE, a),))
        self.assertEqual(r["widths"]["1"]["full"]["NO_SUPPORT_FOLLOWUP"], 1)
        self.assertEqual(r["widths"]["2"]["full"]["NO_ORIGINAL_CAPACITY"], 1)
        self.assertEqual(pivot_witness_followup((), ())["setups"], 0)
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            pivot_witness_followup((), (), mode=MfxMode.PRODUCTION)
