"""Synthetic causal suffix dependency regressions."""
from unittest import TestCase
from test_mfx_p970_civil_day_evidence import START, H, source
from test_mfx_p990_daily_pivot_deficit import rows_for


def clocks_for(rows):
    return {r.day+i*H: r.known for r in rows for i in range(24)}


class P1050Tests(TestCase):
    def test_bridge_excludes_witness_and_current_open_day(self):
        from tools.mfx_p1050_suffix_dependencies import bridge_days
        rows = rows_for((13,14,13,12,13),(7,7,7,7,7))
        self.assertEqual(bridge_days(rows[:3], rows[-1].known), tuple(r.day for r in rows[3:]))
        self.assertEqual(bridge_days(rows[:3], rows[2].known), ())
        with self.assertRaisesRegex(ValueError,"P1050_WINDOW"):
            bridge_days(rows[:3], rows[1].known)


