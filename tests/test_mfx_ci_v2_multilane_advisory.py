import copy
import unittest

from tools.mfx_ci_v2_multilane_advisory import HOT_BLOB, HOT_MODULE, plan, verify


class MultiLaneAdvisoryTests(unittest.TestCase):
    def setUp(self):
        self.groups = {"fixtureA": ["a1", "a2"], "fixtureB": ["b1", "b2"],
                       HOT_MODULE: ["h1", "h2", "h3"]}
        self.inventory = [x for rows in self.groups.values() for x in rows]
        self.weights = {x: i * 100 + 1 for i, x in enumerate(self.inventory)}
        self.capacity = (2, 2, 2, 2)

    def build(self, **kwargs):
        return plan(self.inventory, self.groups, self.weights, self.capacity, **kwargs)

    def test_exact_partition_and_whole_fixture_groups(self):
        p = self.build(hot_blob=HOT_BLOB, fixture_verified=True)
        self.assertEqual(len(p["lanes"]), 8)
        actual = [x for row in p["lanes"].values() for x in row["ids"]]
        self.assertEqual(sorted(actual), sorted(self.inventory))
        self.assertEqual(sum(row["load_ms"] for row in p["lanes"].values()),
                         sum(self.weights.values()))
        for name in ("fixtureA", "fixtureB"):
            self.assertEqual(sum(bool(set(row["ids"]) & set(self.groups[name]))
                                 for row in p["lanes"].values()), 1)
        self.assertFalse(p["acceptance_authority"])
        self.assertFalse(p["native_speed_measured"])

    def test_deterministic_order_and_rebuild(self):
        p = self.build(hot_blob=HOT_BLOB, fixture_verified=True)
        reverse = {k: list(reversed(v)) for k, v in reversed(list(self.groups.items()))}
        q = plan(list(reversed(self.inventory)), reverse, self.weights, self.capacity,
                 hot_blob=HOT_BLOB, fixture_verified=True)
        self.assertEqual(p, q)
        self.assertEqual(verify(p, self.inventory, self.groups, self.weights, self.capacity,
                                hot_blob=HOT_BLOB, fixture_verified=True), p)

    def test_split_guard_and_default_whole_hot(self):
        p = self.build()
        self.assertEqual(sum(bool(set(row["ids"]) & set(self.groups[HOT_MODULE]))
                             for row in p["lanes"].values()), 1)
        with self.assertRaisesRegex(ValueError, "MULTILANE_HOT_IDENTITY"):
            self.build(hot_blob="a"*40, fixture_verified=True)

    def test_invalid_capacity_weights_or_group_partition(self):
        with self.assertRaisesRegex(ValueError, "MULTILANE_CAPACITY"):
            plan(self.inventory, self.groups, self.weights, (2, 2, 2, True))
        self.weights["a1"] = False
        with self.assertRaisesRegex(ValueError, "MULTILANE_WEIGHTS"):
            self.build()
        self.weights["a1"] = 1
        self.groups["fixtureB"].append("a1")
        with self.assertRaisesRegex(ValueError, "MULTILANE_GROUP_PARTITION"):
            self.build()

    def test_exact_verifier_rejects_tampered_receipt(self):
        p = self.build()
        q = copy.deepcopy(p)
        q["lanes"]["0/0"]["load_ms"] += 1
        with self.assertRaisesRegex(ValueError, "MULTILANE_PLAN_DRIFT"):
            verify(q, self.inventory, self.groups, self.weights, self.capacity)

    def test_capacity_and_parallel_penalty_are_explicit(self):
        p = plan(self.inventory, self.groups, self.weights, (2, 1, 2, 1))
        self.assertEqual(len(p["lanes"]), 6)
        for key, row in p["lanes"].items():
            factor = 11000 if key[0] in ("0", "2") else 10000
            self.assertEqual(row["projected_ms"], (row["load_ms"]*factor+9999)//10000)
        with self.assertRaisesRegex(ValueError, "MULTILANE_PENALTY"):
            self.build(parallel_penalty_bps=9999)
