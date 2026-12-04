"""Elapsed observation-time evidence on synthetic nested cutoffs."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from mfx_research import p867_sim_holdout_observation_age as age
from mfx_research.unified_modes import MfxMode


def _clock(*minutes):
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    return tuple(start + timedelta(minutes=i) for i in minutes)


class TestObservationAge(unittest.TestCase):
    def test_p867_irregular_utc_cutoffs_and_exact_microseconds(self):
        times = _clock(0, 3, 12)
        self.assertEqual(age._cutoffs(times), times)
        self.assertEqual(age._elapsed(times[0], times[2]), 720000000)
        self.assertEqual(age._elapsed(times[0], times[0] + timedelta(microseconds=1)), 1)
        for bad in (times[:1], (times[0], times[0]), tuple(reversed(times)),
                    (times[0], times[1].replace(tzinfo=None))):
            with self.assertRaisesRegex(ValueError, "P867"):
                age._cutoffs(bad)
        with self.assertRaisesRegex(ValueError, "P867"):
            age._elapsed(times[2], times[0])

    def test_p868_pending_age_uses_actual_elapsed_time_and_keeps_initial_censoring(self):
        paths = {"a": (0, None), "b": (1, 2), "c": (1, None), "d": (2, None)}
        rows = age._pending_ages(paths, _clock(0, 3, 12), 2)
        self.assertEqual([(r["observed_pending_age_us"], r["members"]) for r in rows],
                         [(720000000, 1), (540000000, 1), (0, 1)])
        self.assertEqual([r["initial_left_censored"] for r in rows], [True, False, False])
        self.assertEqual(age._pending_ages({}, _clock(0, 3), 1), ())

    def test_p869_age_summary_distinguishes_empty_zero_age_and_exact_mean(self):
        times = _clock(0, 3, 12)
        summary = age._age_summary(age._pending_ages({"a": (0, None), "b": (1, None),
                                                    "c": (2, None)}, times, 2))
        self.assertEqual(summary["mean_observed_age_us"], {"numerator": 1260000000, "denominator": 3})
        self.assertEqual(summary["oldest_observed_age_us"], 720000000)
        self.assertEqual(summary["left_censored_members"], 1)
        self.assertIsNone(age._age_summary(())["oldest_observed_age_us"])
        self.assertEqual(age._age_summary(age._pending_ages({"x": (2, None)}, times, 2))
                         ["oldest_observed_age_us"], 0)

    def test_p870_completion_bounds_use_observation_intervals_and_left_censoring(self):
        paths = {"a": (0, 0), "b": (0, 2), "c": (1, 2), "d": (1, 1), "e": (2, None)}
        rows = age._completion_windows(paths, _clock(0, 3, 12))
        indexed = {(r["first_selected_position"], r["first_complete_position"]): r for r in rows}
        self.assertIsNone(indexed[0, 0]["elapsed_upper_bound_us"])
        self.assertEqual(indexed[0, 2]["elapsed_lower_bound_us"], 180000000)
        self.assertEqual(indexed[1, 2]["elapsed_lower_bound_us"], 0)
        self.assertEqual(indexed[1, 2]["elapsed_upper_bound_us"], 720000000)
        self.assertEqual(indexed[1, 1]["elapsed_upper_bound_us"], 180000000)
        self.assertEqual(sum(r["members"] for r in rows), 4)

    def test_p871_interval_exposure_bounds_account_for_unknown_interior_transition_time(self):
        paths = {"a": (0, None), "b": (0, 1), "c": (1, 1), "d": (1, None)}
        row = age._interval_exposure(paths, _clock(0, 3))[0]
        self.assertEqual(row["retained_pending"], 1)
        self.assertEqual(row["previous_pending_completed"], 1)
        self.assertEqual(row["new_selections"], 2)
        self.assertEqual(row["exposure_lower_member_us"], 180000000)
        self.assertEqual(row["exposure_upper_member_us"], 720000000)

    def test_p872_event_age_and_exposure_are_not_double_counted_across_labels(self):
        paths = {(2, "B2", "LONG", "a"): (0, 2),
                 (2, "B3", "LONG", "a"): (0, 1),
                 (3, "B2", "LONG", "a"): (1, None)}
        report = age._parallel_timeline(paths, _clock(0, 3, 12))
        members, events = report["memberships"], report["distinct_events"]
        self.assertEqual(members["cutoffs"][1]["summary"]["pending"], 2)
        self.assertEqual(events["cutoffs"][1]["summary"]["pending"], 1)
        self.assertEqual(members["cutoffs"][1]["summary"]["total_observed_age_us"], 180000000)
        self.assertEqual(events["cutoffs"][1]["summary"]["total_observed_age_us"], 0)
        self.assertEqual(events["observed_duration_us"], 720000000)

    def test_p873_group_age_distinguishes_absence_empty_and_observed_backlog(self):
        a, b = (2, "B2", "LONG"), (2, "B3", "LONG")
        groups = ({"group": a, "observations": ({"present": True}, {"present": True})},
                  {"group": b, "observations": ({"present": False}, {"present": True})})
        rows = age._group_age({(*a, "a"): (0, None)}, _clock(0, 3), groups)
        self.assertEqual(rows[0]["observations"][1]["summary"]["pending"], 1)
        self.assertIsNone(rows[1]["observations"][0]["summary"])
        self.assertEqual(rows[1]["observations"][1]["summary"]["pending"], 0)
        with self.assertRaisesRegex(ValueError, "P873"):
            age._group_age({(*b, "b"): (0, None)}, _clock(0, 3), groups)

    def test_p874_age_exposure_and_completion_reconcile_with_progress_inventory(self):
        from copy import deepcopy
        from mfx_research.p857_sim_holdout_progress import _parallel_flows
        key = (2, "B2", "LONG")
        paths = {(*key, "a"): (0, 1), (*key, "b"): (1, None)}
        times = _clock(0, 3)
        timeline = age._parallel_timeline(paths, times)["memberships"]
        flows = _parallel_flows(paths, 2)
        groups = age._group_age(paths, times, ({"group": key, "observations":
                                               ({"present": True}, {"present": True})},))
        age._reconcile_axis(timeline, flows, "memberships")
        age._reconcile_groups(timeline, groups)
        bad = deepcopy(timeline)
        bad["cutoffs"][1]["summary"]["pending"] += 1
        with self.assertRaisesRegex(ValueError, "P874_PENDING"):
            age._reconcile_axis(bad, flows, "memberships")
        bad = deepcopy(timeline)
        bad["interval_exposure"][0]["new_selections"] += 1
        with self.assertRaisesRegex(ValueError, "P874_INTERVAL"):
            age._reconcile_axis(bad, flows, "memberships")
        with self.assertRaisesRegex(ValueError, "P874_GROUP"):
            age._reconcile_groups(timeline, ())

    def test_p875_nested_synthetic_age_binds_progress_and_observed_clock_without_trade_claims(self):
        from mfx_research.p707_sim_fixed_holdout import seal_holdout_freeze, compute_holdout_evidence
        from mfx_research.p767_sim_validation_artifact import run_validation_artifact
        from test_mfx_p607_sim_m5_source import m5_source
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        old = TestHoldoutComparison()._actual()
        window = replace(old[2], end=old[2].end + timedelta(minutes=5))
        freeze = seal_holdout_freeze(window, *old[3:12])
        evidence = compute_holdout_evidence(freeze, window, *old[3:12], m5_source(319), old[13])
        new = (evidence, freeze, window, *old[3:12], m5_source(319), old[13])
        args = (old, new)
        artifacts = tuple(run_validation_artifact(MfxMode.VALIDATION, *item) for item in args)
        report = age.compare_holdout_observation_age(MfxMode.VALIDATION, artifacts, args)
        timeline = report["timelines"]["memberships"]
        self.assertEqual(timeline["observed_duration_us"], 300000000)
        final = new[0].holdout_report
        self.assertEqual(timeline["cutoffs"][-1]["summary"]["pending"], sum(len(r.unresolved) for r in final.cohorts))
        for event in final.events:
            self.assertNotIn(event.event_id, str(report))
        self.assertEqual(report["action"], "NO_SIGNAL")
        self.assertFalse(report["market_oos_verified"] or report["release_ready"]
                         or report["parameter_selection_authorized"])

    def test_p876_bounded_canonical_age_verification_rebuilds_and_rejects_changed_evidence(self):
        report = {"action": "NO_SIGNAL", "release_ready": False, "elapsed_us": 300000000}
        args = (MfxMode.VALIDATION, (b"a", b"b"), ((), ()))
        expected = age._encode_observation_age(report)
        with patch.object(age, "compare_holdout_observation_age", return_value=report) as build:
            self.assertEqual(age.verify_holdout_observation_age(expected, *args), expected)
            build.assert_called_once_with(*args)
            for bad in (expected + b" ", expected.replace(b"false", b"true"),
                        expected.replace(b"300000000", b"1")):
                with self.assertRaisesRegex(ValueError, "P876_EXACT"):
                    age.verify_holdout_observation_age(bad, *args)
            for bad in (b"", bytearray(expected), b"x" * (age._MAX_AGE_BYTES + 1)):
                with self.assertRaisesRegex(ValueError, "P876_BOUNDED"):
                    age.verify_holdout_observation_age(bad, *args)
        with self.assertRaisesRegex(ValueError, "P876_OBSERVATION_AGE_TOO_LARGE"):
            age._encode_observation_age({"x": "a" * age._MAX_AGE_BYTES})
