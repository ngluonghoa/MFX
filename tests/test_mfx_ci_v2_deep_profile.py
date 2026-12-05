"""Exact occurrence and profile path diagnostics."""
from pathlib import Path
import unittest

from tools import mfx_ci_v2_deep_profile as profile


class DeepProfileTests(unittest.TestCase):
    def setUp(self):
        self.module = profile.TARGET.split(".", 1)[0]
        self.keys = [profile.TARGET] + [f"test-{i}" for i in range(19)]
        self.groups = {self.module: self.keys, "other": ["other"]}
        self.inventory = self.keys + ["other"]

    def test_exact_target_only(self):
        self.assertEqual(profile.select(self.inventory, self.groups, profile.TARGET), [profile.TARGET])
        with self.assertRaisesRegex(ValueError, "DEEP_PROFILE_TARGET"):
            profile.select(self.inventory, self.groups, "other")

    def test_missing_duplicate_or_changed_module_denied(self):
        for ids in (self.keys[:-1], self.keys[:-1] + [profile.TARGET]):
            with self.assertRaisesRegex(ValueError, "DEEP_PROFILE_INVENTORY"):
                profile.select(self.inventory, {self.module: ids}, profile.TARGET)
        with self.assertRaisesRegex(ValueError, "DEEP_PROFILE_DUPLICATE"):
            profile.select(self.inventory, {**self.groups, "other": [profile.TARGET]}, profile.TARGET)
        with self.assertRaisesRegex(ValueError, "DEEP_PROFILE_TARGET"):
            profile.select(self.inventory + [profile.TARGET], self.groups, profile.TARGET)

    def test_source_relative_paths_keep_distinct_functions(self):
        rows = profile.profile_rows({("/root/a/x.py", 1, "f"): (1, 2, 3., 4., {}),
                                     ("/root/b/x.py", 2, "f"): (2, 3, 4., 5., {}),
                                     ("/external/lib.py", 1, "g"): (1, 1, 1., 1., {})}, Path("/root"))
        self.assertEqual([r["file"] for r in rows], ["b/x.py", "a/x.py", "external/lib.py"])
        self.assertEqual(rows[0]["total_calls"], 3)
