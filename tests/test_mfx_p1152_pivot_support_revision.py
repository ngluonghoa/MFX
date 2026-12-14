"""P1152 exact pivot/support row accounting and original visibility."""
import json
from datetime import timedelta
from unittest import TestCase

from mfx_research.unified_modes import MfxMode
from test_mfx_p940_full_d1_joint import clocks
from test_mfx_p278_d1_vintage_research import BASE, row, snap
from test_mfx_p1144_option_b_ordinal_research import candidate
from tools.mfx_p1152_pivot_support_revision import pivot_support_revision


class P1152Tests(TestCase):
    def test_witness_change_and_removal_are_not_backfilled(self):
        a = candidate()
        t = BASE + timedelta(minutes=30)
        b = snap(t, (row(18, high="11.5"),) + a.rows[1:5] + a.rows[6:])
        result = pivot_support_revision(clocks(), ((BASE, a), (t, b)))
        w = result["widths"]["1"]
        self.assertEqual(w["full"]["SUPPORT_REVISED_AND_REMOVED"], 1)
        self.assertEqual(w["support_row_exposures"],
                         {"support_rows": 6, "changed_rows": 1,
                          "removed_rows": 1, "unchanged_rows": 4})
        self.assertFalse(result["original_context_replaced"])
        self.assertNotIn(a.identity, json.dumps(result))

    def test_change_outside_support_does_not_change_frozen_witnesses(self):
        a = candidate()
        t = BASE + timedelta(minutes=30)
        b = snap(t, a.rows[:-1] + (row(25, high="12"),))
        result = pivot_support_revision(clocks(), ((BASE, a), (t, b)))
        self.assertEqual(result["widths"]["1"]["full"]["SUPPORT_UNCHANGED"], 1)
        self.assertEqual(result["widths"]["2"]["full"]["NO_ORIGINAL_CAPACITY"], 1)

    def test_late_original_absent_and_production_denied(self):
        a = candidate()
        result = pivot_support_revision(clocks(), ((BASE + timedelta(minutes=30), a),))
        self.assertEqual(result["widths"]["1"]["full"]["NO_ORIGINAL_CAPACITY"], 1)
        self.assertEqual(pivot_support_revision((), ())["setups"], 0)
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            pivot_support_revision((), (), mode=MfxMode.PRODUCTION)
