"""Regression witnesses for cross-cohort dependency topology."""
from unittest import TestCase


class P1090Tests(TestCase):
    def test_joint_edge_subset_rejects_wrong_witness_at_same_slot(self):
        from tools.mfx_p1090_cohort_topology import edge_partition
        full = {(1, "a"), (1, "b"), (2, "a")}
        self.assertEqual(edge_partition(full, {(1, "a")}),
                         {"full_edges": 3, "joint_edges": 1, "full_only_edges": 2})
        with self.assertRaisesRegex(ValueError, "P1090_COHORT_EDGE_DRIFT"):
            edge_partition(full, {(2, "b")})
