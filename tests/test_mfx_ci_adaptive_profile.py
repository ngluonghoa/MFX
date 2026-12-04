"""Adaptive CI engineering regressions, zero functional checkpoint credit."""
from copy import deepcopy
import unittest

from tools import mfx_ci_adaptive_profile as adaptive
from tools import mfx_ci_shard_benchmark as bench


class TestAdaptiveProfile(unittest.TestCase):
    def setUp(self):
        self.groups = {m: [m + ".test#1"] for m in "abcd"}
        self.inventory = [k for keys in self.groups.values() for k in keys]
        self.weights = {"a": 100, "b": 80, "c": 30, "d": 20}
        self.bins, _ = bench.plan(self.groups, self.weights)
        self.identity = {"sha": "sha", "tree": "tree", "run": "1",
                         "attempt": "1", "python": "3.11"}
        self.outcomes = {k: ["PASS", ""] for k in self.inventory}
        self.receipts = {}
        for p, modules in self.bins.items():
            selected = [k for k in self.inventory
                        if any(k in self.groups[m] for m in modules)]
            self.receipts[p] = {"identity": self.identity, "part": p,
                "inventory": self.inventory, "groups": self.groups,
                "bins": self.bins, "plan_sha256": bench.digest([self.groups, self.bins]),
                "selected": selected, "outcomes": {k: self.outcomes[k] for k in selected},
                "test_seconds": {k: 1. for k in selected}, "elapsed_seconds": 2.}

    def sample(self, receipts=None):
        return adaptive.profile_sample(
            self.receipts if receipts is None else receipts, self.identity, self.weights,
            bench.digest(self.inventory), bench.digest(self.outcomes))

    def test_measured_fixture_overhead_included(self):
        self.assertEqual(self.sample(), dict.fromkeys("abcd", 2000))

    def test_wrong_attempt_rejected(self):
        broken = deepcopy(self.receipts)
        broken["0"]["identity"] = {**self.identity, "attempt": "2"}
        with self.assertRaisesRegex(ValueError, "SHARD_IDENTITY"):
            self.sample(broken)

    def test_missing_timing_rejected(self):
        broken = deepcopy(self.receipts)
        broken["0"]["test_seconds"].clear()
        with self.assertRaisesRegex(ValueError, "TIMING_INVENTORY"):
            self.sample(broken)

    def test_nonfinite_and_negative_timing_rejected(self):
        for bad in (float("nan"), float("inf"), -1, True, "1"):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "INVALID_DURATION"):
                adaptive.duration(bad)

    def test_wall_time_inconsistency_rejected(self):
        broken = deepcopy(self.receipts)
        broken["0"]["elapsed_seconds"] = 0.
        with self.assertRaisesRegex(ValueError, "WALL_TIME_DRIFT"):
            self.sample(broken)

    def test_verifier_digest_drift_rejected(self):
        with self.assertRaisesRegex(ValueError, "SOURCE_VERIFIER_DRIFT"):
            adaptive.profile_sample(self.receipts, self.identity, self.weights,
                                    "other", bench.digest(self.outcomes))

    def test_rolling_median_retains_unknown_fallback(self):
        self.assertEqual(adaptive.rolling_weights(
            [{"a": 100}, {"a": 200}, {"a": 10000, "b": 70}], self.weights),
            {"a": 200, "b": 70, "c": 30, "d": 20})

    def test_bad_history_and_invalid_weight_rejected(self):
        for samples in ([], [{}] * 6, [{"a": True}], [{"a": -1}]):
            with self.subTest(samples=samples), self.assertRaises(ValueError):
                adaptive.rolling_weights(samples, self.weights)

    def test_duplicate_occurrences_conserved(self):
        broken = deepcopy(self.receipts)
        broken["0"]["selected"].append(broken["0"]["selected"][0])
        with self.assertRaisesRegex(ValueError, "SHARD_INVENTORY"):
            self.sample(broken)
