"""Shadow independent-inventory gate regression, engineering only."""
from copy import deepcopy
import unittest

from tools import mfx_ci_shard_benchmark as bench
from tools.mfx_ci_shard_shadow import validate_shards


class TestShadowInventory(unittest.TestCase):
    def setUp(self):
        self.inventory = ["a.1#1", "a.1#2", "b.1#1", "c.1#1", "d.1#1"]
        self.groups = {"a": self.inventory[:2], "b": self.inventory[2:3],
                       "c": self.inventory[3:4], "d": self.inventory[4:]}
        self.weights = {"a": 100, "b": 80, "c": 50, "d": 20}
        self.identity = {"sha": "sha", "tree": "tree", "run": "1",
                         "attempt": "1", "python": "3.11"}
        bins, _ = bench.plan(self.groups, self.weights)
        self.shards = {}
        for part, modules in bins.items():
            assigned = {k for m in modules for k in self.groups[m]}
            selected = [k for k in self.inventory if k in assigned]
            self.shards[part] = {"identity": self.identity, "part": part,
                                 "inventory": self.inventory, "groups": self.groups,
                                 "bins": bins, "plan_sha256": bench.digest([self.groups, bins]),
                                 "selected": selected,
                                 "outcomes": {k: ["PASS", ""] for k in selected}}

    def check(self, shards):
        return validate_shards(self.inventory, self.groups, self.weights, shards, self.identity)

    def test_independent_discovery_keeps_both_occurrences(self):
        self.assertEqual(set(self.check(self.shards)), set(self.inventory))

    def test_all_shards_agree_on_false_inventory_is_rejected(self):
        changed = deepcopy(self.shards)
        for receipt in changed.values():
            receipt["inventory"] = self.inventory[:-1]
        with self.assertRaisesRegex(ValueError, "INDEPENDENT_PLAN_DRIFT"):
            self.check(changed)

    def test_missing_wrong_attempt_and_failed_test_rejected(self):
        changed = deepcopy(self.shards)
        del changed["0"]
        with self.assertRaisesRegex(ValueError, "MISSING_SHARD"):
            self.check(changed)
        changed = deepcopy(self.shards)
        changed["0"]["identity"]["attempt"] = "2"
        with self.assertRaisesRegex(ValueError, "SHARD_IDENTITY"):
            self.check(changed)
        changed = deepcopy(self.shards)
        key = changed["0"]["selected"][0]
        changed["0"]["outcomes"][key] = ["FAIL", ""]
        with self.assertRaisesRegex(ValueError, "NON_SUCCESS_OUTCOME"):
            self.check(changed)

    def test_reordered_selection_and_dropped_outcome_rejected(self):
        changed = deepcopy(self.shards)
        changed["0"]["selected"].reverse()
        with self.assertRaisesRegex(ValueError, "SHARD_INVENTORY"):
            self.check(changed)
        changed = deepcopy(self.shards)
        changed["0"]["outcomes"].clear()
        with self.assertRaisesRegex(ValueError, "SHARD_INVENTORY"):
            self.check(changed)
