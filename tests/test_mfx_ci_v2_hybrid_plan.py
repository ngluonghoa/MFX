"""Exact hybrid outer/inner inventory, fixture and CPU evidence guards."""
import copy
import unittest

from tools import mfx_ci_v2_hybrid_plan as h


def fixture():
    groups = {h.MODULE: [f"hot{i}#1" for i in range(20)],
              "fixture": ["a#1", "a#2"], "other": ["b#1", "b#2"],
              "third": ["c#1"], "fourth": ["d#1"]}
    inventory = [k for ids in groups.values() for k in ids]
    outer = {"0": groups[h.MODULE] + groups["fixture"], "1": groups["other"],
             "2": groups["third"], "3": groups["fourth"]}
    return inventory, groups, outer


class HybridPlanTests(unittest.TestCase):
    def test_only_hot_shard_has_two_workers_exact_inventory(self):
        i, g, o = fixture()
        result = h.plan(i, g, o, {}, h.MODULE_BLOB, True, 2)
        self.assertEqual(result["outer"], o)
        self.assertEqual(result["hot_part"], "0")
        self.assertEqual([len(result["workers"][p]["bins"]) for p in h.PARTS], [2, 1, 1, 1])
        self.assertEqual(sorted(k for p in result["workers"].values() for ids in p["bins"].values()
                                for k in ids), sorted(i))
        self.assertTrue(any(set(g["fixture"]) <= set(ids)
                            for ids in result["workers"]["0"]["bins"].values()))
        self.assertEqual(result, h.plan(i, g, o, {}, h.MODULE_BLOB, True, 2))
        self.assertFalse(result["dispatch_authority"])

    def test_outer_module_split_and_duplicate_rejected(self):
        i, g, o = fixture()
        broken = copy.deepcopy(o)
        broken["0"].remove("a#2")
        broken["1"].append("a#2")
        with self.assertRaisesRegex(ValueError, "HYBRID_OUTER_MODULE_DRIFT"):
            h.plan(i, g, broken, {}, h.MODULE_BLOB, True, 2)
        broken["1"].append("a#2")
        with self.assertRaisesRegex(ValueError, "HYBRID_OUTER_PARTITION"):
            h.plan(i, g, broken, {}, h.MODULE_BLOB, True, 2)

    def test_module_pin_fixture_guard_and_worker_count(self):
        i, g, o = fixture()
        for pin, verified in (("bad", True), (h.MODULE_BLOB, False), (h.MODULE_BLOB, 1)):
            with self.assertRaisesRegex(ValueError, "HYBRID_MODULE_GUARD"):
                h.plan(i, g, o, {}, pin, verified, 2)
        for workers in (True, 0, 3):
            with self.assertRaisesRegex(ValueError, "HYBRID_WORKERS"):
                h.plan(i, g, o, {}, h.MODULE_BLOB, True, workers)

    def test_cpu_quota_unknown_and_fractional_are_not_overstated(self):
        self.assertIsNone(h.cpu_budget(4)["effective_whole_cpus"])
        self.assertEqual(h.cpu_budget(4, "max 100000")["effective_whole_cpus"], 4)
        self.assertEqual(h.cpu_budget(4, "150000 100000")["effective_whole_cpus"], 1)
        self.assertEqual(h.cpu_budget(4, "50000 100000")["effective_whole_cpus"], 0)
        self.assertEqual(h.cpu_budget(2, "400000 100000")["effective_whole_cpus"], 2)
        for quota in ("max 0", "-1 100000", "invalid", "0 100000"):
            with self.assertRaisesRegex(ValueError, "HYBRID_CPU_QUOTA"):
                h.cpu_budget(4, quota)

    def test_one_worker_preserves_outer_plan(self):
        i, g, o = fixture()
        result = h.plan(i, g, o, {}, h.MODULE_BLOB, True, 1)
        self.assertEqual({p: row["bins"]["0"] for p, row in result["workers"].items()}, o)
