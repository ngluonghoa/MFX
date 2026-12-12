"""Bridge-block regression: descriptive graph diagnostics only."""
from unittest import TestCase


class P1130Tests(TestCase):
    def test_bridge_identity_distinguishes_leaf_and_cycle_with_tagged_nodes(self):
        from tools.mfx_p1130_bridge_blocks import bridge_edges
        edges = {(1, 1), (1, 2), (2, 1), (2, 2), (3, 1), (4, 4)}
        self.assertEqual(bridge_edges(edges), {(3, 1), (4, 4)})
        self.assertEqual(bridge_edges(set()), set())
