"""Regression witnesses for exact graph quotient compression."""
from unittest import TestCase


class P1110Tests(TestCase):
    def test_twin_classes_require_exact_neighbors_not_equal_degrees(self):
        from tools.mfx_p1110_graph_quotient import twin_classes
        self.assertEqual(set(twin_classes({1:{"a"},2:{"b"},3:{"a"}})),
                         {frozenset({1,3}),frozenset({2})})
