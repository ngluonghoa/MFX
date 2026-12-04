"""Regression evidence for bounded synthetic elapsed-deadline ascertainment."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import unittest
from unittest.mock import patch

from mfx_research import p877_sim_holdout_deadline_bounds as bounds
from mfx_research.unified_modes import MfxMode


class TestDeadlineBounds(unittest.TestCase):
    def test_p877_requires_exact_positive_canonical_caller_horizons(self):
        self.assertEqual(bounds._horizons((1, 300000000)), (1, 300000000))
        for bad in ((), [1], (True,), (0,), (-1,), (1.0,), (1, 1),
                    (2, 1), tuple(range(1, 10)), (2**63,)):
            with self.assertRaisesRegex(ValueError, "P877"):
                bounds._horizons(bad)


    def test_p878_completed_bounds_keep_equality_and_initial_censoring_conservative(self):
        def state(lo, hi, horizon):
            return bounds._complete_state({"elapsed_lower_bound_us": lo,
                                           "elapsed_upper_bound_us": hi,
                                           "initial_left_censored": hi is None}, horizon)
        self.assertEqual(state(0, 10, 10), "definite_by")
        self.assertEqual(state(11, 20, 10), "definite_not_by")
        self.assertEqual(state(10, 20, 10), "indeterminate")
        self.assertEqual(state(0, None, 100), "indeterminate")
        self.assertEqual(state(11, None, 10), "definite_not_by")
        with self.assertRaisesRegex(ValueError, "P878"):
            state(5, 4, 10)


    def test_p879_pending_is_not_assumed_complete_and_exact_age_can_rule_out_deadline(self):
        row = {"observed_pending_age_us": 10, "initial_left_censored": False}
        self.assertEqual(bounds._pending_state(row, 10), "definite_not_by")
        self.assertEqual(bounds._pending_state(row, 11), "indeterminate")
        self.assertEqual(bounds._pending_state(dict(row, initial_left_censored=True), 5),
                         "definite_not_by")
        with self.assertRaisesRegex(ValueError, "P879"):
            bounds._pending_state(dict(row, observed_pending_age_us=True), 10)


    def test_p880_counts_keep_pending_distinct_and_conserve_multiplicities(self):
        window = {"elapsed_lower_bound_us": 0, "elapsed_upper_bound_us": 10,
                  "initial_left_censored": False, "members": 2}
        bucket = {"observed_pending_age_us": 20, "initial_left_censored": False,
                  "members": 3}
        row = bounds._deadline_rows((window,), (bucket,), (10,))[0]
        self.assertEqual(row["selected"], 5)
        self.assertEqual(row["total"], {"definite_by": 2, "definite_not_by": 3,
                                        "indeterminate": 0})
        self.assertEqual(row["pending_observations"]["definite_by"], 0)
        self.assertEqual(bounds._deadline_rows((), (), (10,))[0]["selected"], 0)
        with self.assertRaisesRegex(ValueError, "P880"):
            bounds._deadline_rows((dict(window, members=True),), (), (10,))


    def test_p881_event_axis_is_not_a_sum_of_multiple_label_memberships(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        times = (start, start + timedelta(microseconds=10))
        paths = {(2, "B2", "LONG", "a"): (0, 1),
                 (2, "B3", "LONG", "a"): (0, 1)}
        timelines = bounds.age._parallel_timeline(paths, times)
        result = bounds._parallel_rows(timelines, (10,))
        self.assertEqual(result["memberships"][0]["selected"], 2)
        self.assertEqual(result["distinct_events"][0]["selected"], 1)
        self.assertEqual(result["distinct_events"][0]["total"]["indeterminate"], 1)
        timelines["memberships"]["cutoffs"][-1]["summary"]["pending"] = 1
        with self.assertRaisesRegex(ValueError, "P881"):
            bounds._parallel_rows(timelines, (10,))


    def test_p882_group_absence_is_not_zero_historical_evidence(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        times = (start, start + timedelta(microseconds=10))
        a, b = (2, "B2", "LONG"), (2, "B3", "LONG")
        paths = {(*a, "a"): (0, 1), (*b, "b"): (1, None)}
        states = ({"group": a, "observations": ({"present": True}, {"present": False})},
                  {"group": b, "observations": ({"present": False}, {"present": True})})
        groups = bounds.age._group_age(paths, times, states)
        rows = bounds._group_rows(groups, paths, times, (10,))
        self.assertFalse(rows[0]["present_at_final_cutoff"])
        self.assertEqual(rows[0]["historical_selected"], 1)
        self.assertEqual(rows[1]["horizons"][0]["pending_observations"]["indeterminate"], 1)
        groups[1]["observations"][-1]["summary"]["pending"] = 0
        with self.assertRaisesRegex(ValueError, "P882"):
            bounds._group_rows(groups, paths, times, (10,))


    def test_p883_monotone_deadline_bounds_and_membership_groups_reconcile(self):
        from copy import deepcopy
        window = {"elapsed_lower_bound_us": 11, "elapsed_upper_bound_us": 20,
                  "initial_left_censored": False, "members": 1}
        rows = bounds._deadline_rows((window,), (), (10, 15, 20))
        axes = {"memberships": rows, "distinct_events": rows}
        groups = ({"horizons": rows},)
        bounds._reconcile(axes, groups)
        self.assertEqual([r["total"]["definite_by"] for r in rows], [0, 0, 1])
        bad = deepcopy(rows)
        bad[1]["total"]["definite_not_by"] = 2
        with self.assertRaisesRegex(ValueError, "P883_HORIZON"):
            bounds._check_monotone(bad)
        with self.assertRaisesRegex(ValueError, "P883_GROUP"):
            bounds._reconcile(axes, ())


    def test_p884_actual_nested_sim_deadline_report_conserves_final_inventory(self):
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
        report = bounds.compare_holdout_deadline_bounds(MfxMode.VALIDATION, artifacts, args,
                                                       (1, 300000000, 600000000))
        final = new[0].holdout_report
        expected = sum(len(row.complete) + len(row.unresolved) for row in final.cohorts)
        self.assertEqual([r["selected"] for r in report["axes"]["memberships"]], [expected] * 3)
        self.assertEqual(report["action"], "NO_SIGNAL")
        self.assertFalse(report["market_oos_verified"] or report["release_ready"]
                         or report["parameter_selection_authorized"])
        for event in final.events:
            self.assertNotIn(event.event_id, str(report))


    def test_p885_export_is_bounded_canonical_and_binds_exact_horizon_order(self):
        args = (MfxMode.VALIDATION, (b"a", b"b"), ((), ()), (10, 20))
        report = {"action": "NO_SIGNAL", "release_ready": False, "horizons_us": (10, 20)}
        with patch.object(bounds, "compare_holdout_deadline_bounds", return_value=report) as build:
            self.assertEqual(bounds.export_holdout_deadline_bounds(*args),
                             b'{"action":"NO_SIGNAL","horizons_us":[10,20],"release_ready":false}')
            build.assert_called_once_with(*args)
        with self.assertRaisesRegex(ValueError, "P885"):
            bounds._encode_deadline_bounds({"x": "a" * bounds._MAX_DEADLINE_BYTES})


    def test_p886_independent_rebuild_rejects_changed_horizons_authority_and_bytes(self):
        args = (MfxMode.VALIDATION, (b"a", b"b"), ((), ()))
        def report(mode, artifacts, arguments, horizons):
            return {"action": "NO_SIGNAL", "release_ready": False, "horizons_us": horizons}
        with patch.object(bounds, "compare_holdout_deadline_bounds", side_effect=report) as build:
            expected = bounds.export_holdout_deadline_bounds(*args, (10, 20))
            build.reset_mock()
            self.assertEqual(bounds.verify_holdout_deadline_bounds(expected, *args, (10, 20)), expected)
            build.assert_called_once_with(*args, (10, 20))
            for bad in (expected + b" ", expected.replace(b"false", b"true")):
                with self.assertRaisesRegex(ValueError, "P886_EXACT"):
                    bounds.verify_holdout_deadline_bounds(bad, *args, (10, 20))
            with self.assertRaisesRegex(ValueError, "P886_EXACT"):
                bounds.verify_holdout_deadline_bounds(expected, *args, (10, 21))
            for bad in (b"", bytearray(expected), b"x" * (bounds._MAX_DEADLINE_BYTES + 1)):
                with self.assertRaisesRegex(ValueError, "P886_BOUNDED"):
                    bounds.verify_holdout_deadline_bounds(bad, *args, (10, 20))
