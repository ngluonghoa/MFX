"""Regression guards for the isolated P667 same-runner worker experiment."""
import copy
import unittest

from tools import mfx_ci_v2_selective as selective
from tools import mfx_ci_v2_workers as workers


class WorkerTests(unittest.TestCase):
    def test_pinned_partition_preserves_all_and_only_twenty_occurrences(self):
        keys = [f"p{i}" for i in range(20)]
        inventory = ["outside", *keys]
        groups = {selective.MODULE: keys, "other": ["outside"]}
        for count in (1, 2):
            plan = workers.worker_plan(inventory, groups, {}, count)
            selected, subset, bins, loads = plan
            self.assertEqual(selected, keys)
            self.assertEqual(subset, {selective.MODULE: keys})
            self.assertEqual(sorted(k for ids in bins.values() for k in ids), sorted(keys))
            self.assertEqual(len(bins), count)
            self.assertEqual(sum(loads), 20000)
            self.assertEqual(plan, workers.worker_plan(inventory, groups, {}, count))

    def test_reject_missing_occurrence_or_unsupported_worker_count(self):
        keys = [f"p{i}" for i in range(20)]
        groups = {selective.MODULE: keys}
        with self.assertRaisesRegex(ValueError, "WORKER_INVENTORY"):
            workers.worker_plan(keys[:-1], groups, {}, 2)
        for count in (0, 3, True):
            with self.assertRaisesRegex(ValueError, "WORKER_COUNT"):
                workers.worker_plan(keys, groups, {}, count)

    def test_paired_exact_evidence_fail_closed(self):
        serial = {"identity": {"sha": "a"*40}, "keys": ["x"],
                  "outcomes": {"x": ["PASS", ""]}, "coverage": {"a": [1]},
                  "wall_seconds": 2, "worker_test_seconds": [1.9]}
        parallel = {**serial, "wall_seconds": 1, "worker_test_seconds": [0.9]}
        result = workers.compare_phases(serial, parallel)
        self.assertFalse(result["acceptance_authority"])
        self.assertTrue(result["exact_subset_coverage_equal"])
        self.assertEqual(result["test_count"], 1)
        for field, value in (("identity", {}), ("keys", []), ("outcomes", {}),
                             ("coverage", {})):
            changed = copy.deepcopy(parallel)
            changed[field] = value
            with self.assertRaisesRegex(ValueError, "WORKER_PAIRED_DRIFT:" + field):
                workers.compare_phases(serial, changed)
