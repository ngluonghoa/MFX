"""Engineering-only scaling, occupancy and profile selection regressions."""
import unittest
from tools import mfx_ci_adaptive_scaling as scale
from tools import mfx_ci_regression_profile as profile
from tools import mfx_ci_shard_benchmark as bench


class ScalingTests(unittest.TestCase):
    def setUp(self):
        self.groups = {str(i): [f"test{i}#1"] for i in range(16)}
        weights = {m: 100000 for m in self.groups}
        self.versions = {"3.11": weights, "3.12": weights.copy()}

    def model(self, capacity, occupied, **kw):
        return scale.evaluate(self.groups, self.versions, capacity, occupied, **kw)

    def test_four_slots_no_false_gain_from_extra_shards(self):
        result = self.model(4, 0)
        self.assertEqual(result["selected_count"], 4)

    def test_eight_slots_do_not_imply_eight_shards_per_version(self):
        self.assertEqual(self.model(8, 0)["selected_count"], 4)

    def test_sixteen_slots_can_choose_eight_per_version(self):
        result = self.model(16, 0)
        self.assertEqual(result["selected_count"], 8)
        self.assertLess(result["candidates"]["8"]["makespan_ms"],
                        result["candidates"]["4"]["makespan_ms"])

    def test_competing_jobs_reduce_capacity(self):
        self.assertEqual(self.model(8, 4)["selected_count"], 4)
        self.assertEqual(self.model(4, 4)["decision"], "DEFER_NO_CAPACITY")
        self.assertIsNone(self.model(4, 4)["selected_count"])

    def test_every_plan_preserves_module_and_occurrence_inventory(self):
        for count, candidate in self.model(8, 0)["candidates"].items():
            for plan in candidate["plans"].values():
                self.assertEqual(len(plan["bins"]), int(count))
                self.assertEqual(sorted(m for b in plan["bins"].values() for m in b),
                                 sorted(self.groups))

    def test_invalid_capacity_and_weights_fail_closed(self):
        for cap, occ in ((0, 0), (4, 5), (True, 0), (4, -1)):
            with self.assertRaisesRegex(ValueError, "SCALE_CAPACITY"):
                self.model(cap, occ)
        self.versions["3.11"].pop("0")
        with self.assertRaisesRegex(ValueError, "SCALE_WEIGHTS"):
            self.model(8, 0)

    def test_shard_context_restores_even_after_exception(self):
        original = bench.PARTS
        with self.assertRaises(RuntimeError):
            with scale.shard_count(8):
                self.assertEqual(len(bench.PARTS), 8)
                raise RuntimeError("test")
        self.assertEqual(bench.PARTS, original)

    def test_schedule_keeps_each_job_once_no_lane_overlap(self):
        jobs = {"a": 8, "b": 3, "c": 5, "d": 1}
        plan = scale.schedule(jobs, 2)
        self.assertEqual(sorted(x["job"] for x in plan["jobs"]), sorted(jobs))
        for lane in (0, 1):
            rows = [x for x in plan["jobs"] if x["lane"] == lane]
            self.assertTrue(all(a["end_ms"] <= b["start_ms"]
                                for a, b in zip(rows, rows[1:])))

    def test_profile_preserves_occurrences_and_order(self):
        inventory = ["a#1", "b#1", "a#2"]
        groups = {"a": ["a#1", "a#2"], "b": ["b#1"]}
        self.assertEqual(profile.selected_occurrences(inventory, groups, ("a",)),
                         ["a#1", "a#2"])
        for targets in (("a", "a"), ("unknown",), ()):
            with self.assertRaisesRegex(ValueError, "PROFILE_TARGETS"):
                profile.selected_occurrences(inventory, groups, targets)


if __name__ == "__main__":
    unittest.main()
