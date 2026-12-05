"""Pinned rolling scheduling integration; no checkpoint or publisher authority."""
from copy import deepcopy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from tools import mfx_ci_shard_benchmark as bench
from tools import mfx_ci_adaptive_consumer as consumer


class PinnedScheduleIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.groups = {m: [m + "#1"] for m in (
            "test_mfx_p647_sim_rolling_schedule_plan",
            "test_mfx_p667_sim_multi_horizon_study",
            "test_mfx_p867_sim_holdout_observation_age",
            "test_mfx_p877_sim_holdout_deadline_bounds", "new_module")}
        self.inventory = [k for ids in self.groups.values() for k in ids]
        self.identity = {"sha": "a"*40, "tree": "b"*40, "run": "1",
                         "attempt": "1", "python": "3.11"}

    def schedule(self):
        return bench.scheduling_plan(self.inventory, self.groups, self.identity)

    def test_pinned_profile_and_version_specific_weights(self):
        profile = json.loads(bench.ROLLING_PROFILE.read_text())
        self.assertEqual(bench.digest(profile), bench.ROLLING_DIGEST)
        schedule = self.schedule()
        self.assertEqual(schedule["mode"], "rolling")
        self.assertEqual(schedule["profile_sha256"], bench.ROLLING_DIGEST)
        heavy = "test_mfx_p667_sim_multi_horizon_study"
        self.assertEqual(schedule["weights"][heavy], 521440)
        self.assertEqual(schedule["weight_sources"]["test_mfx_p877_sim_holdout_deadline_bounds"], "default")
        self.assertEqual(schedule["weight_sources"]["new_module"], "default")
        self.identity["python"] = "3.12"
        self.assertEqual(self.schedule()["weights"][heavy], 714576)
        self.assertFalse(schedule["acceptance_authority"])

    def test_missing_and_corrupt_profile_fallback_is_exact(self):
        fallback = json.loads(bench.WEIGHTS.read_text())["module_milliseconds"]
        expected = consumer.prepare_plan(self.inventory, self.groups, self.identity,
                                         fallback, bench.STATIC_DIGEST)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "profile.json"
            with patch.object(bench, "ROLLING_PROFILE", path):
                for corrupt in (False, True):
                    if corrupt:
                        path.write_text("{}")
                    current = self.schedule()
                    self.assertEqual(current["mode"], "static")
                    self.assertEqual(current["bins"], expected["bins"])
                    self.assertEqual(current["weights"], expected["weights"])

    def test_receipt_digest_binds_identity_discovery_and_weights(self):
        schedule = self.schedule()
        receipt = bench.schedule_evidence(schedule)
        self.assertEqual(receipt, bench.schedule_evidence(self.schedule()))
        for field, value in (("identity", {**self.identity, "attempt": "2"}),
                             ("discovery_sha256", "0"*64),
                             ("weights", {**schedule["weights"], "new_module": 2})):
            tampered = deepcopy(schedule)
            tampered[field] = value
            self.assertNotEqual(bench.schedule_evidence(tampered), receipt)


if __name__ == "__main__":
    unittest.main()
