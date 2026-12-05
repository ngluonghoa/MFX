"""Fail-closed V2 partition and receipt regressions; no functional credit."""
import copy
import unittest
from tools import mfx_ci_v2_selective as v2
from tools import mfx_ci_shard_benchmark as bench


class SelectiveTests(unittest.TestCase):
    def setUp(self):
        self.inventory = ["a1", "a2", "b1", "b2", "c1"]
        self.groups = {"a": ["a1", "a2"], "b": ["b1", "b2"], "c": ["c1"]}
        self.timings = {"a1": 100, "a2": 100, "b1": 20, "b2": 20, "c1": 10}
        self.identity = {"sha": "a"*40, "tree": "b"*40, "run": "1",
                         "attempt": "1", "python": "3.11"}

    def test_only_allowed_module_splits(self):
        bins, loads = v2.allocate(self.inventory, self.groups, self.timings, 2, {"a"})
        self.assertEqual(sorted(loads), [110, 140])
        self.assertTrue(any(set(self.groups["b"]) <= set(ids) for ids in bins.values()))
        self.assertEqual(bins, v2.allocate(self.inventory, self.groups, self.timings, 2, {"a"})[0])
        self.assertEqual(sorted(k for ids in bins.values() for k in ids), sorted(self.inventory))

    def test_duplicate_missing_and_empty_rejected(self):
        for groups in ({"a": ["a1", "a1"]}, {"a": self.inventory[:-1]}):
            with self.assertRaisesRegex(ValueError, "V2_GROUP_PARTITION"):
                v2.allocate(self.inventory, groups, self.timings, 2, {"a"})
        with self.assertRaisesRegex(ValueError, "V2_PLAN_PARTITION"):
            v2.allocate(self.inventory, self.groups, self.timings, 10, {"a"})

    def test_exact_receipt_rejects_identity_partition_outcome_drift(self):
        bins, loads = v2.allocate(self.inventory, self.groups, self.timings, 2, {"a"})
        records = {p: {"identity": self.identity, "part": p, "mode": "selective",
                       "inventory": self.inventory, "groups": self.groups, "bins": bins,
                       "estimated_ms": loads, "plan_sha256": bench.digest(
                           ["selective", self.groups, bins, loads]),
                       "selected": ids, "outcomes": {k: ["PASS", ""] for k in ids},
                       "test_seconds": {k: 0.01 for k in ids}, "elapsed_seconds": 1}
                   for p, ids in bins.items()}
        def verify(receipts):
            return v2.validate_receipts("selective", self.inventory, self.groups,
                                        self.identity, bins, loads, receipts)
        self.assertEqual(set(verify(records)), set(self.inventory))
        for field, bad in (("identity", {}), ("selected", []), ("mode", "baseline"),
                           ("plan_sha256", "0"*64), ("test_seconds", {})):
            changed = copy.deepcopy(records)
            changed["0"][field] = bad
            with self.assertRaisesRegex(ValueError, "V2_RECEIPT_DRIFT"):
                verify(changed)
        changed = copy.deepcopy(records)
        changed["0"]["outcomes"][bins["0"][0]] = ["FAIL", ""]
        with self.assertRaisesRegex(ValueError, "V2_OUTCOME"):
            verify(changed)

    def test_timing_rejects_invalid_values(self):
        for value in (True, float("nan"), float("inf"), -1, 3601, "1"):
            with self.assertRaisesRegex(ValueError, "V2_TIMING"):
                v2.milliseconds(value)
