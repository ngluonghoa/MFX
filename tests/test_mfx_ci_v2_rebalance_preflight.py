import unittest
from tools import mfx_ci_v2_rebalance as replay
from tools import mfx_ci_v2_rebalance_preflight as preflight


class FreshRebalanceTests(unittest.TestCase):
    def setUp(self):
        self.groups = {replay.MODULE: [f"h{i}" for i in range(20)],
                       **{f"m{i}": [f"x{i}", f"y{i}"] for i in range(8)}}
        self.old = [k for ids in self.groups.values() for k in ids]
        self.weights = dict.fromkeys(self.old, 1000)
        self.weights["x0"] = 9000

    def test_added_occurrences_are_explicit_and_old_weights_preserved(self):
        groups = {**self.groups, "new": ["fresh"]}
        current = self.old + ["fresh"]
        weights, new, estimate = preflight.extend_weights(current, groups, self.old, self.groups, self.weights)
        self.assertEqual(new, ["fresh"])
        self.assertEqual(weights["fresh"], estimate)
        self.assertEqual({k: weights[k] for k in self.old}, self.weights)
        self.assertGreaterEqual(estimate, 1000)

    def test_removed_reordered_or_regrouped_history_is_rejected(self):
        cases = [(self.old[:-1], {**self.groups, "m7": ["x7"]}, "ORDER_OR_REMOVAL"),
                 (list(reversed(self.old)), self.groups, "ORDER_OR_REMOVAL"),
                 (self.old, {**self.groups, "m0": ["x0", "y1"], "m1": ["x1", "y0"]}, "REGROUPED")]
        for current, groups, reason in cases:
            with self.subTest(reason=reason), self.assertRaisesRegex(ValueError, reason):
                preflight.extend_weights(current, groups, self.old, self.groups, self.weights)

    def test_fresh_plan_is_deterministic_complete_and_advisory(self):
        groups = {**self.groups, "new": ["fresh"]}
        current = self.old + ["fresh"]
        baseline = {str(i): current[i::4] for i in range(4)}
        historical = (self.old, self.groups, self.weights, [1, 2, 3, 4])
        result = preflight.make_plan(current, groups, historical, baseline, replay.MODULE_BLOB, True)
        self.assertEqual(result, preflight.make_plan(current, groups, historical, baseline, replay.MODULE_BLOB, True))
        self.assertEqual(sorted(k for ids in result["rebalance"]["outer"].values() for k in ids), sorted(current))
        self.assertFalse(result["acceptance_authority"])
        self.assertFalse(result["dispatch_authority"])
        self.assertEqual(result["new_occurrences"], ["fresh"])

    def test_baseline_partition_and_fixture_guard(self):
        historical = (self.old, self.groups, self.weights, [1, 2, 3, 4])
        with self.assertRaisesRegex(ValueError, "BASELINE_PARTITION"):
            preflight.make_plan(self.old, self.groups, historical, {}, replay.MODULE_BLOB, True)
        baseline = {str(i): self.old[i::4] for i in range(4)}
        with self.assertRaisesRegex(ValueError, "FIXTURE_GUARD"):
            preflight.make_plan(self.old, self.groups, historical, baseline, replay.MODULE_BLOB, False)
