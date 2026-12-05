"""Hermetic profile-consumer tests; experimental, no checkpoint credit."""
import copy
import json
from pathlib import Path
import tempfile
import unittest

from tools import mfx_ci_adaptive_consumer as consumer
from tools import mfx_ci_shard_benchmark as bench


class AdaptiveConsumerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "profile.json"
        self.groups = {m: [m + "#1"] for m in ("a", "b", "c", "d", "new")}
        self.inventory = [x for ids in self.groups.values() for x in ids]
        self.fallback = {"a": 100, "b": 200, "c": 300, "d": 400}
        self.identity = {"sha": "a" * 40, "tree": "b" * 40, "run": "4",
                         "attempt": "1", "python": "3.11"}
        sources = []
        for i in range(1, 4):
            receipt = {k: "a" * 64 for k in ("discovery_sha256", "outcomes_sha256",
                "weights_sha256", "receipts_sha256")}
            sources.append({"sha": str(i) * 40, "tree": "b" * 40,
                            "run": str(i), "attempt": "1",
                            "versions": {v: receipt.copy() for v in consumer.VERSIONS}})
        versions = {}
        for v, a in (("3.11", 900), ("3.12", 700)):
            weights = {"a": a, "b": 999, "c": 300, "d": 500}
            versions[v] = {"module_milliseconds": weights,
                "sample_counts": {"a": 3, "b": 1, "c": 0, "d": 2},
                "weights_sha256": bench.digest(weights)}
        self.candidate = {"schema": consumer.SCHEMA, "sources": sources,
            "fallback_sha256": bench.digest(self.fallback), "versions": versions,
            "source_native_status_verified_here": False, "acceptance_authority": False,
            "publication_authority": False}

    def write(self):
        self.path.write_text(json.dumps(self.candidate))
        return bench.digest(self.candidate)

    def inputs(self):
        return (self.inventory, self.groups, self.identity, self.fallback,
                bench.digest(self.fallback))

    def plan(self, digest):
        return consumer.prepare_plan(*self.inputs(), self.path, digest)

    def test_version_specific_low_sample_and_new_module_fallback(self):
        digest = self.write()
        plan = self.plan(digest)
        self.assertEqual(plan["weights"], {"a": 900, "b": 200, "c": 300,
            "d": 500, "new": 1000})
        self.assertEqual(plan["mode"], "rolling")
        self.assertEqual(plan["weight_sources"], {"a": "rolling", "b": "static",
            "c": "static", "d": "rolling", "new": "default"})
        self.identity["python"] = "3.12"
        self.assertEqual(self.plan(digest)["weights"]["a"], 700)

    def test_missing_or_unpinned_profile_static_plan(self):
        for digest, reason in (("a" * 64, "PROFILE_UNAVAILABLE"),
                               (None, "PROFILE_NOT_PINNED")):
            result = self.plan(digest)
            self.assertEqual(result["mode"], "static")
            self.assertEqual(result["selection_reason"], reason)
            self.assertEqual(result["bins"], consumer.prepare_plan(*self.inputs())["bins"])

    def test_digest_mismatch_static_not_partial(self):
        self.write()
        result = self.plan("f" * 64)
        self.assertEqual(result["selection_reason"], "PROFILE_REJECTED")
        self.assertTrue(all(v != "rolling" for v in result["weight_sources"].values()))

    def test_duplicate_json_and_malformed_candidate(self):
        digest = self.write()
        for value in ('{"schema":1,"schema":2}', '{"bad":', 'null'):
            self.path.write_text(value)
            self.assertEqual(self.plan(digest)["selection_reason"], "PROFILE_REJECTED")

    def test_invalid_static_baseline_is_fatal(self):
        with self.assertRaisesRegex(ValueError, "STATIC_BASELINE_INVALID"):
            consumer.prepare_plan(*self.inputs()[:-1], "f" * 64)

    def test_authority_or_fallback_drift_rejects_even_pinned_candidate(self):
        for key, value in (("publication_authority", True),
                           ("fallback_sha256", "f" * 64)):
            old = self.candidate[key]
            self.candidate[key] = value
            self.assertEqual(self.plan(self.write())["mode"], "static")
            self.candidate[key] = old

    def test_source_duplicate_and_out_of_range_sample_counts(self):
        old = self.candidate["sources"][1]["run"]
        self.candidate["sources"][1]["run"] = "1"
        self.assertEqual(self.plan(self.write())["mode"], "static")
        self.candidate["sources"][1]["run"] = old
        self.candidate["versions"]["3.11"]["sample_counts"]["a"] = 4
        self.assertEqual(self.plan(self.write())["mode"], "static")

    def test_other_python_corruption_rejects_entire_profile(self):
        self.candidate["versions"]["3.12"]["module_milliseconds"]["a"] = 123
        self.assertEqual(self.plan(self.write())["mode"], "static")

    def test_plan_rebuild_preserves_occurrences_and_denies_tamper(self):
        digest = self.write()
        plan = self.plan(digest)
        self.assertEqual(sorted(m for b in plan["bins"].values() for m in b),
                         sorted(self.groups))
        self.assertEqual(consumer.verify_plan(plan, *self.inputs(), self.path, digest), plan)
        modified = copy.deepcopy(plan)
        modified["identity"]["attempt"] = "2"
        with self.assertRaisesRegex(ValueError, "PLAN_REBUILD_DRIFT"):
            consumer.verify_plan(modified, *self.inputs(), self.path, digest)

    def test_discovery_drift_is_fatal(self):
        self.groups["b"] = ["a#1"]
        with self.assertRaisesRegex(ValueError, "PLAN_DISCOVERY_PARTITION"):
            self.plan(self.write())
