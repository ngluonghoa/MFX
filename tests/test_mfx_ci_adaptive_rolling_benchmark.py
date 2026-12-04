"""Hermetic exact rolling benchmark regressions; engineering only."""
import copy
import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch

from tools import mfx_ci_adaptive_consumer as consumer
from tools import mfx_ci_adaptive_rolling_benchmark as rolling
from tools import mfx_ci_shard_benchmark as bench


class RollingBenchmarkTests(unittest.TestCase):
    def setUp(self):
        self.groups = {m: [m + "#1"] for m in ("a", "b", "c", "d", "e")}
        self.inventory = [k for v in self.groups.values() for k in v]
        self.identity = {"sha": "a"*40, "tree": "b"*40, "run": "1",
                         "attempt": "1", "python": "3.11"}
        self.weights = {m: 1000 for m in self.groups}
        self.args = (self.inventory, self.groups, self.identity, self.weights,
                     bench.digest(self.weights))
        self.plan = rolling.make_plan("static", *self.args)
        part = "0"
        selected = [k for m in self.plan["bins"][part] for k in self.groups[m]]
        self.receipt = {
            "identity": self.identity, "part": part,
            "inventory": self.inventory, "groups": self.groups,
            "bins": self.plan["bins"], "plan_sha256": self.plan["plan_sha256"],
            "estimated_ms": self.plan["loads_ms"], "selected": selected,
            "test_seconds": {k: 0.2 for k in selected}, "elapsed_seconds": 1.0,
            "rolling_benchmark": rolling.metadata("static", self.plan),
        }

    def verify(self, receipt):
        return rolling.verify_receipt("static", receipt, self.plan,
                                       self.inventory, self.groups, "0")

    def test_static_plan_does_not_need_candidate(self):
        self.assertEqual(self.plan["mode"], "static")
        self.assertIsNone(self.plan["profile_sha256"])
        self.assertEqual(self.verify(self.receipt), 1.0)

    def test_unavailable_rolling_profile_never_silently_benchmarks_static(self):
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "ROLLING_BENCH_PROFILE_REQUIRED"):
                rolling.make_plan("rolling", *self.args, Path(tmp)/"missing.json",
                                  "a"*64)

    def test_pinned_rolling_plan_accepted_but_wrong_digest_rejected(self):
        candidate = dict(self.plan, mode="rolling", profile_sha256="c"*64)
        with patch.object(consumer, "prepare_plan", return_value=candidate):
            self.assertEqual(rolling.make_plan("rolling", *self.args,
                                               profile_digest="c"*64), candidate)
            with self.assertRaisesRegex(ValueError, "ROLLING_BENCH_PROFILE_REQUIRED"):
                rolling.make_plan("rolling", *self.args, profile_digest="d"*64)

    def test_mode_or_receipt_digest_drift_rejected(self):
        for key, value in (("mode", "rolling"), ("plan_receipt_sha256", "e"*64),
                           ("weights_sha256", "e"*64), ("profile_sha256", "e"*64)):
            receipt = copy.deepcopy(self.receipt)
            receipt["rolling_benchmark"][key] = value
            with self.assertRaisesRegex(ValueError, "ROLLING_BENCH_RECEIPT_BINDING"):
                self.verify(receipt)

    def test_identity_partition_or_load_drift_rejected(self):
        for key, value in (("identity", {}), ("bins", {}), ("estimated_ms", [0]*4),
                           ("inventory", []), ("part", "1")):
            receipt = copy.deepcopy(self.receipt)
            receipt[key] = value
            with self.assertRaisesRegex(ValueError, "ROLLING_BENCH_PLAN_DRIFT"):
                self.verify(receipt)

    def test_missing_or_impossible_timing_rejected(self):
        receipt = copy.deepcopy(self.receipt)
        receipt["test_seconds"] = {}
        with self.assertRaisesRegex(ValueError, "ROLLING_BENCH_TIMING_INVENTORY"):
            self.verify(receipt)
        receipt = copy.deepcopy(self.receipt)
        receipt["elapsed_seconds"] = 0.01
        with self.assertRaisesRegex(ValueError, "ROLLING_BENCH_TIMING_DRIFT"):
            self.verify(receipt)


if __name__ == "__main__":
    unittest.main()
