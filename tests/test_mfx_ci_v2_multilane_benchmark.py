import unittest

from tools.mfx_ci_v2_multilane_advisory import plan
from tools.mfx_ci_v2_multilane_benchmark import adapt


class MultiLaneBenchmarkTests(unittest.TestCase):
    def test_exact_partition_and_original_discovery_order(self):
        ids = [f"x{i}" for i in reversed(range(16))]
        groups = {key: [key] for key in ids}
        model = plan(ids, groups, dict.fromkeys(ids, 1), (2, 2, 2, 2))
        p = adapt(ids, groups, model)
        actual = [key for row in p["outer"].values() for key in row]
        self.assertEqual(sorted(actual), sorted(ids))
        for row in p["workers"].values():
            for selected in row["bins"].values():
                self.assertEqual(selected, [key for key in ids if key in selected])
        self.assertFalse(p["acceptance_authority"])

    def test_refuse_empty_worker_or_wrong_capacity(self):
        ids = ["a", "b", "c", "d"]
        groups = {key: [key] for key in ids}
        with self.assertRaisesRegex(ValueError, "MULTILANE_EMPTY_LANE"):
            adapt(ids, groups, plan(ids, groups, dict.fromkeys(ids, 1), (2, 2, 2, 2)))
        with self.assertRaisesRegex(ValueError, "MULTILANE_ADAPT_CAPACITY"):
            adapt(ids, groups, plan(ids, groups, dict.fromkeys(ids, 1), (1, 1, 1, 1)))
