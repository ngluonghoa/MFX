"""Regression tests for private graph resilience profiles."""
from unittest import TestCase


class P1100Tests(TestCase):
    def test_slot_containment_distinguishes_equal_and_strict(self):
        from tools.mfx_p1100_graph_resilience import slot_containment
        self.assertEqual(slot_containment({(1,"a"),(2,"a"),(2,"b"),(3,"a")}),
                         {"equal":1,"strict_containment":2})
