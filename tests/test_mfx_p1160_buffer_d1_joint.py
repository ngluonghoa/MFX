"""P1160 original vintage and exact same-setup boundary join."""
from dataclasses import replace
from datetime import timedelta
from unittest import TestCase

from mfx_research.unified_modes import MfxMode
from test_mfx_p940_full_d1_joint import clocks
from test_mfx_p278_d1_vintage_research import BASE
from test_mfx_p1144_option_b_ordinal_research import candidate
from test_mfx_p1145_private_buffer_research import path, receipt
from tools.mfx_p1160_buffer_d1_joint import buffer_d1_joint


class P1160Tests(TestCase):
    def test_original_capacity_join_and_no_late_backfill(self):
        seq = clocks()
        a = candidate()
        b = replace(receipt(path(None), path(None)),
                    cutoff_utc=seq[0][1] - timedelta(minutes=45))
        r = buffer_d1_joint((b,), seq, ((BASE, a),), (0,))
        self.assertEqual(r["widths"]["1"]["0"]["DIRECTION_PRESENT"]["INTACT_OBSERVED_GRID"], 2)
        self.assertEqual(r["widths"]["2"]["0"]["NO_CAPACITY"]["INTACT_OBSERVED_GRID"], 2)
        late = buffer_d1_joint((b,), seq, ((BASE+timedelta(minutes=30), a),), (0,))
        self.assertEqual(late["widths"]["1"]["0"]["NO_CAPACITY"]["INTACT_OBSERVED_GRID"], 2)
        self.assertFalse(late["original_context_replaced"])

    def test_exact_clock_and_denominator_rejected(self):
        b = receipt(None, None)
        with self.assertRaisesRegex(ValueError, "CLOCK_DRIFT"):
            buffer_d1_joint((b,), clocks(), (), (0,))
        with self.assertRaisesRegex(ValueError, "DENOMINATOR"):
            buffer_d1_joint((b,), clocks(), (), ())
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            buffer_d1_joint((), (), (), (), mode=MfxMode.PRODUCTION)
