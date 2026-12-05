import json
import unittest
from pathlib import Path
from unittest.mock import patch
from tools import mfx_ci_v2_profile as profile


class PersistentProfileTests(unittest.TestCase):
    def test_pinned_full_profile_and_tamper(self):
        data = json.loads(profile.PROFILE.read_text())
        self.assertEqual(profile.validate_profile(data), data)
        data["hot"][0][1] += 1
        with self.assertRaisesRegex(ValueError, "PROFILE_V2_IDENTITY"):
            profile.validate_profile(data)

    def test_module_sum_and_unknown_weights(self):
        hot = [f"h{i}" for i in range(20)]
        groups = {profile.replay.MODULE: hot, "known": ["a", "b"], "new": ["x", "y"]}
        inventory = hot + ["a", "b", "x", "y"]
        data = {"hot_group_sha256": profile.bench.digest(hot),
                "hot": [[profile.bench.digest(k)[:16], 1, 2] for k in hot],
                "modules": [[profile.bench.digest(["a", "b"])[:16], 40, 80]]}
        for version, expected in (("3.11", 40), ("3.12", 80)):
            w, unknown = profile.weights_for(inventory, groups, version, data)
            self.assertEqual(w["a"] + w["b"], expected)
            self.assertEqual([w["x"], w["y"]], [1000, 1000])
            self.assertEqual(unknown, ["new"])
        data["hot_group_sha256"] = "wrong"
        with self.assertRaisesRegex(ValueError, "HOT_GROUP"):
            profile.weights_for(inventory, groups, "3.11", data)

    def test_missing_optional_profile_selects_exact_v1(self):
        baseline = {"0": ["a"]}
        with patch.object(profile.selective, "plan_for", return_value=(baseline, [1000])):
            got = profile.prepare({"a": object()}, {"m": ["a"]}, {"python": "3.11"},
                                  Path("/nonexistent/mfx-profile.json"))
        self.assertEqual(got, {"mode": "v1", "reason": "PROFILE_OR_FIXTURE_UNAVAILABLE",
                               "baseline": baseline, "baseline_loads": [1000]})
