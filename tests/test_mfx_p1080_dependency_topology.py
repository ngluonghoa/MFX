"""Exact private dependency topology regressions."""
from unittest import TestCase


class P1080Tests(TestCase):
    def test_edge_relation_deduplicates_only_within_kind(self):
        from tools.mfx_p1080_dependency_topology import KINDS, edge_relation
        links = {kind: {} for kind in KINDS}
        links["fixed_absent"] = {1: ["a", "a", "b"]}
        links["added_absent"] = {1: ["a"]}
        result = edge_relation(links)
        self.assertEqual(result["fixed_absent"], {(1, "a"), (1, "b")})
        self.assertEqual(result["added_absent"], {(1, "a")})
        links["fixed_late"] = {2: []}
        with self.assertRaisesRegex(ValueError, "P1080_EMPTY_NEIGHBORHOOD"):
            edge_relation(links)
        del links["fixed_late"]
        with self.assertRaisesRegex(ValueError, "P1080_KIND_GRID"):
            edge_relation(links)
