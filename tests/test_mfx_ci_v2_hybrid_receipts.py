"""Regression guards for independent hybrid child and parent receipt validation."""
import copy
import unittest

from tools import mfx_ci_v2_hybrid_plan as planner
from tools import mfx_ci_v2_hybrid_receipts as receipt


def fixture():
    plan = {"workers": {"0": {"bins": {"0": ["a"], "1": ["b"]}}},
            "outer": {"0": ["a", "b"]}, "plan_sha256": "a"*64}
    identity = {"sha": "a"*40, "tree": "b"*40, "run": "1", "attempt": "1", "python": "3.11"}
    rows = {p: {"identity": identity.copy(), "outer_part": "0", "worker": p,
                "plan_sha256": plan["plan_sha256"], "selected": keys,
                "outcomes": {k: ["PASS", ""] for k in keys}, "test_seconds": {k: 1.5 for k in keys},
                "elapsed_seconds": 2} for p, keys in plan["workers"]["0"]["bins"].items()}
    return plan, identity, rows


class HybridReceiptTests(unittest.TestCase):
    def test_parallel_wall_is_not_total_worker_time(self):
        plan, identity, rows = fixture()
        result = receipt.aggregate(plan, "0", identity, rows)
        self.assertEqual(result["elapsed_seconds"], 4)
        self.assertEqual(result["worker_elapsed_seconds"], [2, 2])
        self.assertEqual(result["worker_receipt_sha256"], planner.digest(rows))
        parent = {**result, "identity": identity, "part": "0", "mode": "hybrid",
                  "hybrid_plan_sha256": plan["plan_sha256"], "wall_seconds": 2.1}
        self.assertEqual(receipt.check_parent(parent, plan, "0", identity, rows), result)
        parent["wall_seconds"] = 1
        with self.assertRaisesRegex(ValueError, "HYBRID_PARENT_WALL_DRIFT"):
            receipt.check_parent(parent, plan, "0", identity, rows)

    def test_wrong_identity_or_partition_rejected(self):
        plan, identity, rows = fixture()
        for key, value in (("identity", {}), ("selected", ["b"]), ("plan_sha256", "b"*64),
                           ("worker", "1"), ("outer_part", "1"), ("test_seconds", {})):
            r = copy.deepcopy(rows)
            r["0"][key] = value
            with self.assertRaisesRegex(ValueError, "HYBRID_RECEIPT_DRIFT"):
                receipt.aggregate(plan, "0", identity, r)
        with self.assertRaisesRegex(ValueError, "HYBRID_RECEIPT_SET"):
            receipt.aggregate(plan, "0", identity, {"0": rows["0"]})

    def test_bad_outcome_and_timing_rejected(self):
        plan, identity, rows = fixture()
        for value in (["FAIL", ""], ["PASS", "drift"], ["SKIP", None]):
            r = copy.deepcopy(rows)
            r["0"]["outcomes"]["a"] = value
            with self.assertRaisesRegex(ValueError, "HYBRID_RECEIPT_OUTCOME"):
                receipt.aggregate(plan, "0", identity, r)
        for value in (True, float("nan"), -1, 4):
            r = copy.deepcopy(rows)
            r["0"]["test_seconds"]["a"] = value
            with self.assertRaisesRegex(ValueError, "HYBRID_RECEIPT_TIMING"):
                receipt.aggregate(plan, "0", identity, r)

    def test_parent_drift_detected(self):
        plan, identity, rows = fixture()
        result = receipt.aggregate(plan, "0", identity, rows)
        parent = {**result, "identity": identity, "part": "0", "mode": "hybrid",
                  "hybrid_plan_sha256": plan["plan_sha256"], "wall_seconds": 2.1}
        for key, value in (("outcomes", {}), ("elapsed_seconds", 2), ("worker_receipt_sha256", "0"*64)):
            changed = copy.deepcopy(parent)
            changed[key] = value
            with self.assertRaisesRegex(ValueError, "HYBRID_PARENT_RECEIPT_DRIFT"):
                receipt.check_parent(changed, plan, "0", identity, rows)
