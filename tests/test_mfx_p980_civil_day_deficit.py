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


class P981Tests(TestCase):
    def test_native_h4_gap_and_late_seal(self):
        from test_a04_p66_readonly_m5_h4_live_parity import native_batch
        from tools.mfx_p980_civil_day_deficit import h4_day_occupancy
        labels = tuple((START+i*4*H).strftime("%Y-%m-%d %H:%M:%S") for i in (0,1,3,4,5))
        bars = native_batch(labels).closed_bars
        history = tuple((START+(i+1)*4*H+H, (bar,))
                        for i,bar in zip((0,1,3,4,5),bars))
        self.assertEqual(h4_day_occupancy(history,START,START+24*H),
                         {"expected":6,"visible":4,"later_sealed":1,"absent":1})
        self.assertEqual(h4_day_occupancy(history,START,START+25*H)["visible"],5)
