"""Exact causal daily deficit regression evidence."""
from datetime import timedelta
from unittest import TestCase
from test_mfx_p970_civil_day_evidence import START, H, source, SEAL_DELAY
from tools.mfx_p980_civil_day_deficit import day_occupancy, m5_slot_clocks


class P980Tests(TestCase):
    def test_missing_slot_and_late_seal_are_not_equivalent(self):
        clocks = m5_slot_clocks(*source(24, missing=(5,)))
        at_close = day_occupancy(clocks, START, START+24*H, H)
        self.assertEqual(at_close, {"expected":24,"visible":22,"later_sealed":1,"absent":1})
        self.assertEqual(day_occupancy(clocks, START, START+24*H+SEAL_DELAY, H),
                         {"expected":24,"visible":23,"later_sealed":0,"absent":1})
        with self.assertRaisesRegex(ValueError, "P980_CLOSED_DAY_GRID_REQUIRED"):
            day_occupancy(clocks, START, START+23*H, H)
