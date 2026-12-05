"""Synthetic guards for measured-capacity advice, no functional credit."""
import copy
import unittest

from tools import mfx_ci_v2_capacity as model


def reports():
    return {v: {"identity": {"sha": "a"*40, "tree": "b"*40, "run": "1", "attempt": "1", "python": v},
                "test_count": 5208, "discovery_sha256": "c"*64, "outcomes_sha256": "d"*64,
                "coverage_sha256": "e"*64, "exact_outcomes_equal": True, "exact_coverage_equal": True,
                "acceptance_authority": False,
                "shard_seconds": {"baseline": [600]*4, "selective": [400]*6}}
            for v in model.VERSIONS}


class CapacityTests(unittest.TestCase):
    def test_unknown_or_occupied_never_promotes(self):
        self.assertEqual(model.advise(reports(), None, None)["selected_count"], 4)
        self.assertEqual(model.advise(reports(), 12, 4)["selected_count"], 4)
        self.assertIsNone(model.advise(reports(), 4, 4)["selected_count"])

    def test_twelve_slots_can_support_six_candidate_but_not_dispatch(self):
        result = model.advise(reports(), 12, 0)
        self.assertEqual(result["selected_count"], 6)
        self.assertFalse(result["dispatch_authority"])
        self.assertFalse(result["acceptance_authority"])

    def test_work_conserving_bounds_cover_actual_two_waves(self):
        self.assertEqual(model.bounds([6, 4, 2], 3)["upper_ms"], 6)
        value = model.bounds([6, 4, 2], 2)
        self.assertLessEqual(value["lower_ms"], 8)
        self.assertGreaterEqual(value["upper_ms"], 8)
        self.assertEqual(value["runner_work_ms"], 12)

    def test_pair_drift_or_coverage_failure_rejected(self):
        for field, value in (("coverage_sha256", "0"*64), ("test_count", 5209),
                             ("exact_coverage_equal", False), ("acceptance_authority", True)):
            data = reports()
            data["3.12"][field] = value
            with self.assertRaisesRegex(ValueError, "CAPACITY_(PAIR_DRIFT|EVIDENCE)"):
                model.advise(data, 12, 0)

    def test_timing_and_capacity_rejected(self):
        for value in (True, float("nan"), -1, 0):
            data = reports()
            data["3.11"]["shard_seconds"]["selective"][0] = value
            with self.assertRaisesRegex(ValueError, "CAPACITY_TIMING"):
                model.advise(data, 12, 0)
        for cap, occ in ((True, 0), (8, 9), (None, 0), (0, 0)):
            with self.assertRaisesRegex(ValueError, "CAPACITY_ASSUMPTIONS"):
                model.advise(reports(), cap, occ)
