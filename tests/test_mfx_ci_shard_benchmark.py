"""CI benchmark accounting negative tests; zero functional checkpoint credit."""
from copy import deepcopy
import io
import unittest

from tools import mfx_ci_shard_benchmark as bench


class TestShardBenchmark(unittest.TestCase):
    def setUp(self):
        self.groups = {"a": ["a.1", "a.2"], "b": ["b.1"], "c": ["c.1"], "d": ["d.1"]}
        self.bins, _ = bench.plan(self.groups, {"a": 100, "b": 80, "c": 30, "d": 20})
        ids = [i for group in self.groups.values() for i in group]
        self.identity = {"sha": "sha", "tree": "tree", "run": "1", "attempt": "1", "python": "3.11"}
        self.serial = {"identity": self.identity, "part": "serial", "groups": self.groups,
                       "bins": self.bins, "inventory": ids, "selected": ids,
                       "plan_sha256": bench.digest([self.groups, self.bins]),
                       "outcomes": {i: ["PASS", ""] for i in ids}}
        self.shards = {}
        for p, modules in self.bins.items():
            selected = [i for m in modules for i in self.groups[m]]
            self.shards[p] = {**deepcopy(self.serial), "part": p, "selected": selected,
                              "outcomes": {i: ["PASS", ""] for i in selected}}

    def test_balanced_plan_keeps_modules_and_is_deterministic(self):
        self.assertEqual(bench.plan(self.groups, {})[0], bench.plan(dict(reversed(list(self.groups.items()))), {})[0])
        self.assertEqual(set(m for v in self.bins.values() for m in v), set(self.groups))
        self.assertEqual(bench.validate(self.serial, self.shards, self.identity), 5)

    def test_missing_shard_and_wrong_identity_fail_closed(self):
        broken = deepcopy(self.shards)
        del broken["0"]
        with self.assertRaisesRegex(ValueError, "MISSING_SHARD"):
            bench.validate(self.serial, broken, self.identity)
        broken = deepcopy(self.shards)
        broken["0"]["identity"]["sha"] = "other"
        with self.assertRaisesRegex(ValueError, "SHARD_IDENTITY"):
            bench.validate(self.serial, broken, self.identity)

    def test_duplicate_and_missing_outcomes_fail_closed(self):
        broken = deepcopy(self.shards)
        broken["0"]["selected"].append(broken["0"]["selected"][0])
        with self.assertRaisesRegex(ValueError, "SHARD_INVENTORY"):
            bench.validate(self.serial, broken, self.identity)
        broken = deepcopy(self.shards)
        broken["0"]["outcomes"].clear()
        with self.assertRaisesRegex(ValueError, "SHARD_INVENTORY"):
            bench.validate(self.serial, broken, self.identity)

    def test_changed_outcome_and_plan_fail_closed(self):
        broken = deepcopy(self.shards)
        first = broken["0"]["selected"][0]
        broken["0"]["outcomes"][first] = ["SKIP", "not equivalent"]
        with self.assertRaisesRegex(ValueError, "REGRESSION_OUTCOME_DRIFT"):
            bench.validate(self.serial, broken, self.identity)
        broken = deepcopy(self.shards)
        broken["0"]["plan_sha256"] = "forged"
        with self.assertRaisesRegex(ValueError, "SHARD_PLAN_DRIFT"):
            bench.validate(self.serial, broken, self.identity)

    def test_coverage_signature_binds_executed_branches(self):
        report = {"meta": {"version": "7.10.7", "branch_coverage": True},
                  "files": {"a.py": {"executed_branches": [[1, 2]]}}, "totals": {}}
        changed = deepcopy(report)
        changed["files"]["a.py"]["executed_branches"] = [[1, 3]]
        self.assertNotEqual(bench.coverage_signature(report), bench.coverage_signature(changed))
        changed["meta"]["branch_coverage"] = False
        with self.assertRaisesRegex(ValueError, "COVERAGE_IDENTITY"):
            bench.coverage_signature(changed)

    def test_discovery_occurrences_preserve_repeated_raw_test_ids(self):
        class Example(unittest.TestCase):
            def test_same(self):
                pass
        one, two = Example("test_same"), Example("test_same")
        inventory, groups = bench.enumerate_occurrences([one, two])
        keys = list(inventory)
        self.assertEqual(keys, [one.id() + "#1", one.id() + "#2"])
        self.assertEqual(list(groups.values()), [keys])
        expected = list(inventory.items())
        result = unittest.TextTestRunner(
            stream=io.StringIO(),
            resultclass=lambda *args: bench.RecordedResult(*args, expected=expected),
        ).run(unittest.TestSuite([one, two]))
        self.assertTrue(result.wasSuccessful())
        self.assertEqual(result.testsRun, 2)
        self.assertEqual(result.outcomes, {key: ["PASS", ""] for key in keys})
