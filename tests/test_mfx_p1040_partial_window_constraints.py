"""Regression witnesses for causal same-source partial-window constraints."""
from unittest import TestCase
from test_mfx_p970_civil_day_evidence import H, START
from test_mfx_p1030_partial_price_evidence import prices


class P1040Tests(TestCase):
    def test_only_visible_slots_supply_bounds(self):
        from tools.mfx_p1040_partial_window_constraints import visible_day_bounds
        index = {START: (START+H, prices()), START+H: (START+25*H, prices(10,20,1,10))}
        self.assertEqual(visible_day_bounds(index, START, START+24*H, H), (False,11,9))
        self.assertEqual(visible_day_bounds(index, START, START+25*H, H), (False,20,1))
