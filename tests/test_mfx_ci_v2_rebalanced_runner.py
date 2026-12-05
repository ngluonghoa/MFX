import unittest
from tools import mfx_ci_v2_rebalance as replay
from tools import mfx_ci_v2_rebalance_preflight as fresh
from tools import mfx_ci_v2_rebalanced_runner as runner


class RebalancedRunnerTests(unittest.TestCase):
    def setUp(self):
        self.groups = {replay.MODULE: [f"h{i}" for i in range(20)],
                       **{f"m{i}": [f"x{i}", f"y{i}"] for i in range(10)}}
        self.inventory = [k for ids in self.groups.values() for k in ids]
        baseline = {str(i): self.inventory[i::4] for i in range(4)}
        old = (self.inventory, self.groups, dict.fromkeys(self.inventory, 1000), [1, 2, 3, 4])
        self.advisory = fresh.make_plan(self.inventory, self.groups, old, baseline, replay.MODULE_BLOB, True)

    def test_exact_outer_and_worker_translation(self):
        p = runner.worker_plan(self.inventory, self.groups, self.advisory)
        self.assertEqual([len(p["workers"][str(i)]["bins"]) for i in range(4)], [2, 1, 1, 1])
        self.assertEqual(p["outer"], self.advisory["rebalance"]["outer"])
        self.assertEqual(sorted(k for ids in p["outer"].values() for k in ids), sorted(self.inventory))
        self.assertEqual(p, runner.worker_plan(self.inventory, self.groups, self.advisory))
        self.assertFalse(p["dispatch_authority"])

    def test_tampered_plan_hash_or_partition_rejected(self):
        self.advisory["rebalance"]["outer"]["0"].pop()
        with self.assertRaisesRegex(ValueError, "PLAN_HASH"):
            runner.worker_plan(self.inventory, self.groups, self.advisory)
        result = self.advisory["rebalance"]
        result["plan_sha256"] = replay.digest({k: v for k, v in result.items() if k != "plan_sha256"})
        with self.assertRaisesRegex(ValueError, "OUTER_PARTITION"):
            runner.worker_plan(self.inventory, self.groups, self.advisory)
