"""Bridge-block regression: descriptive graph diagnostics only."""
from unittest import TestCase


class P1130Tests(TestCase):
    def test_bridge_identity_distinguishes_leaf_and_cycle_with_tagged_nodes(self):
        from tools.mfx_p1130_bridge_blocks import bridge_edges
        edges = {(1, 1), (1, 2), (2, 1), (2, 2), (3, 1), (4, 4)}
        self.assertEqual(bridge_edges(edges), {(3, 1), (4, 4)})
        self.assertEqual(bridge_edges(set()), set())


class P1131Tests(TestCase):
    def test_bridge_free_partition_keeps_both_isolated_endpoint_types(self):
        from tools.mfx_p1130_bridge_blocks import bridge_blocks
        edges = {(1, "a"), (1, "b"), (2, "a"), (2, "b"), (3, "a"), (4, "z")}
        self.assertEqual(set(bridge_blocks(edges)), {
            frozenset({(0, 1), (0, 2), (1, "a"), (1, "b")}),
            frozenset({(0, 3)}), frozenset({(0, 4)}), frozenset({(1, "z")})})
