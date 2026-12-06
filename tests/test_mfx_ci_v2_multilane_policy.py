import unittest
from unittest.mock import patch

from tools import mfx_ci_v2_multilane_advisory as advisory
from tools import mfx_ci_v2_multilane_policy as policy
from tools import mfx_ci_v2_profile as profile


class MultilanePolicyTests(unittest.TestCase):
    def setUp(self):
        self.inventory = [f"t{i}" for i in reversed(range(24))]
        self.groups = {advisory.HOT_MODULE: self.inventory[:8]}
        self.groups.update({f"g{i}": self.inventory[i:i+2] for i in range(8, 24, 2)})
        self.weights = dict.fromkeys(self.inventory, 100)
        self.legacy = {"workers": {"0": {"bins": {"0": self.inventory[:12],
                                                   "1": self.inventory[12:16]}},
                                   "1": {"bins": {"0": self.inventory[16:18]}},
                                   "2": {"bins": {"0": self.inventory[18:20]}},
                                   "3": {"bins": {"0": self.inventory[20:]}}}}

    def test_measured_adapter_keeps_exact_order_and_whole_groups(self):
        result = policy.select(self.inventory, self.groups, self.weights, self.legacy)
        self.assertIsNotNone(result)
        plan, loads = result
        lanes = [v for row in plan["workers"].values() for v in row["bins"].values()]
        self.assertEqual(len(lanes), 8)
        self.assertCountEqual([k for lane in lanes for k in lane], self.inventory)
        for lane in lanes:
            self.assertEqual(lane, [k for k in self.inventory if k in lane])
        for group, ids in self.groups.items():
            if group != advisory.HOT_MODULE:
                self.assertEqual(sum(bool(set(ids) & set(lane)) for lane in lanes), 1)
        self.assertEqual(loads, [max(plan["workers"][p]["estimated_ms"]) for p in policy.bench.PARTS])
        self.assertFalse(plan["acceptance_authority"])
        self.assertEqual(result, policy.select(self.inventory, self.groups, self.weights, self.legacy))

    def test_no_modeled_gain_retains_old_plan(self):
        candidate, _ = policy.select(self.inventory, self.groups, self.weights, self.legacy)
        self.assertIsNone(policy.select(self.inventory, self.groups, self.weights, candidate))

    def test_unavailable_candidate_retains_old_verified_plan(self):
        with patch.object(profile.multilane, "select", side_effect=ValueError("candidate drift")):
            self.assertIsNone(profile.multilane_candidate(self.inventory, self.groups,
                                                          self.weights, self.legacy))

    def test_invalid_inventory_is_not_accepted(self):
        with self.assertRaisesRegex(ValueError, "MULTILANE_INVENTORY"):
            policy.select(self.inventory + [self.inventory[0]], self.groups, self.weights, self.legacy)
