import unittest
from unittest.mock import patch
from tools import mfx_ci_v2_profile_runner as runtime


class PersistentRunnerTests(unittest.TestCase):
    def test_cpu_capacity_degrades_to_sequential_without_changing_partition(self):
        for affinity, quota, expected in ((4, "max 100000", 2), (4, "100000 100000", 1),
                                          (1, None, 1), (2, None, 2)):
            budget = runtime.cpu.cpu_budget(affinity, quota)
            self.assertEqual(runtime.parallelism(budget, 2), expected)
            self.assertEqual(runtime.parallelism(budget, 1), 1)

    def test_forged_budget_rejected(self):
        budget = runtime.cpu.cpu_budget(4, "100000 100000")
        budget["effective_whole_cpus"] = 4
        with self.assertRaisesRegex(ValueError, "CPU_EVIDENCE"):
            runtime.parallelism(budget, 2)

    def test_parent_profile_and_cpu_evidence_required(self):
        p = {"profile_sha256": runtime.profile.PROFILE_DIGEST,
             "worker_parallelism": 1, "cpu_budget": runtime.cpu.cpu_budget(1, None)}
        with patch.object(runtime.evidence, "check_parent") as verify:
            runtime.validate_parent(p, {}, "0", {}, {"0": {}, "1": {}})
            verify.assert_called_once()
            p["worker_parallelism"] = 2
            with self.assertRaisesRegex(ValueError, "PROFILE_OR_CPU_DRIFT"):
                runtime.validate_parent(p, {}, "0", {}, {"0": {}, "1": {}})
