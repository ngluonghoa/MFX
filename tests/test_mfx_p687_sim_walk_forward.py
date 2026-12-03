"""Regression tests for a predeclared multi-horizon walk-forward design."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import unittest

from mfx_research.p657_sim_forward_observations import SimForwardHorizon
from mfx_research.p667_sim_multi_horizon_study import SimFixedHorizonProfile
from mfx_research.p687_sim_walk_forward import SimWalkForwardPlan, SimWalkForwardWindow


def _clock(minutes: int) -> datetime:
    return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=minutes)


def _plan() -> SimWalkForwardPlan:
    profile = SimFixedHorizonProfile((SimForwardHorizon(1), SimForwardHorizon(3)))
    return SimWalkForwardPlan(profile, (
        SimWalkForwardWindow(_clock(0), _clock(60), _clock(70), _clock(110)),
        SimWalkForwardWindow(_clock(20), _clock(110), _clock(120), _clock(160)),
    ), 2)


class TestP687WalkForwardPlan(unittest.TestCase):
    def test_canonical_predeclared_rolling_plan(self):
        plan = _plan()
        self.assertEqual(plan.plan_sha256, _plan().plan_sha256)
        self.assertNotEqual(plan.plan_sha256, replace(plan, embargo_m5=1).plan_sha256)

    def test_reject_overlap_reverse_and_insufficient_embargo(self):
        plan = _plan()
        first, second = plan.windows
        for windows in ((second, first),
                        (first, replace(second, train_end=_clock(90),
                                        validation_start=_clock(100))),
                        (first, replace(second, train_end=_clock(115)))):
            with self.assertRaises(ValueError):
                replace(plan, windows=windows)

    def test_reject_off_grid_or_insufficient_horizon_capacity(self):
        plan = _plan()
        first, second = plan.windows
        with self.assertRaises(ValueError):
            replace(first, train_start=_clock(1))
        with self.assertRaises(ValueError):
            replace(plan, windows=(replace(first, train_start=_clock(50)), second))
        with self.assertRaises(ValueError):
            replace(plan, embargo_m5=True)


    def test_p688_half_open_clock_assignment_and_both_purges(self):
        from mfx_research.p687_sim_walk_forward import _clock_partition
        window = _plan().windows[0]
        for start, end, expected in (
            (0, 15, "TRAIN"), (45, 60, "TRAIN"),
            (50, 65, "PURGED_TRAIN_BOUNDARY"), (60, 75, "EMBARGO_OR_GAP"),
            (70, 85, "VALIDATION"), (95, 110, "VALIDATION"),
            (100, 115, "PURGED_VALIDATION_BOUNDARY"), (110, 125, "OUTSIDE"),
        ):
            self.assertEqual(_clock_partition(window, _clock(start), _clock(end)), expected)
        with self.assertRaises(ValueError):
            _clock_partition(window, _clock(15), _clock(15))


    def test_p689_fold_cutoff_not_final_archive_clock_controls_eligibility(self):
        from mfx_research.p687_sim_walk_forward import _causal_partition
        w = _plan().windows[0]
        self.assertEqual(_causal_partition(w, _clock(40), _clock(55), "COMPLETE", _clock(60)), "TRAIN")
        self.assertEqual(_causal_partition(w, _clock(40), _clock(55), "COMPLETE", _clock(61)),
                         "PURGED_TRAIN_LATE_KNOWLEDGE")
        self.assertEqual(_causal_partition(w, _clock(80), _clock(95), "COMPLETE", _clock(111)),
                         "PURGED_VALIDATION_LATE_KNOWLEDGE")
        self.assertEqual(_causal_partition(w, _clock(80), _clock(95), "NOT_KNOWN_AT_EVALUATION", None),
                         "VALIDATION_UNRESOLVED")
        with self.assertRaises(ValueError):
            _causal_partition(w, _clock(40), _clock(55), "COMPLETE", _clock(50))
        with self.assertRaises(ValueError):
            _causal_partition(w, _clock(40), _clock(55), "PENDING_HORIZON", _clock(60))


    def test_p690_actual_replay_is_rebuilt_and_each_fold_is_bound(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template, point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows, SimRollingEventInputs, replay_planned_rolling_schedule
        from mfx_research.p687_sim_walk_forward import project_walk_forward
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        archive, cases, coverage = archive_fixture()
        template = seal_rolling_recipe_template(archive, cases[0], coverage)
        plan = plan_rolling_windows(archive, template, 0, 1, timedelta(hours=1))
        point = point_from_archive_case(cases[0])
        inputs = (SimRollingEventInputs(point.window.event_id, point.window.decision,
                                        point.window.quote, point.terms),)
        receipt = replay_planned_rolling_schedule(archive, template, plan, inputs)
        d = point.window.decision
        m = timedelta(minutes=1)
        profile = SimFixedHorizonProfile((SimForwardHorizon(1), SimForwardHorizon(3)))
        design = SimWalkForwardPlan(profile, (
            SimWalkForwardWindow(d-60*m, d-30*m, d, d+20*m),
            SimWalkForwardWindow(d-60*m, d+20*m, d+30*m, d+50*m),
        ), 0)
        args = (receipt, archive, template, plan, inputs, archive.decision, design)
        rows = project_walk_forward(*args)
        self.assertEqual(tuple(r.fold_index for r in rows), (0, 1))
        self.assertEqual(tuple(r.event_id for r in rows), (point.window.event_id,)*2)
        self.assertTrue(rows[0].joint_partition.endswith("VALIDATION") or
                        "VALIDATION" in rows[0].joint_partition)
        self.assertIn("TRAIN", rows[1].joint_partition)
        self.assertNotEqual(rows[0].evidence_sha256, rows[1].evidence_sha256)
        with self.assertRaises(ValueError):
            project_walk_forward(replace(receipt, release_ready=True), *args[1:])


    def test_p691_purged_and_nonentry_labels_never_expose_signed_outcomes(self):
        from decimal import Decimal
        from unittest.mock import patch
        from mfx_research.p667_sim_multi_horizon_study import SimHorizonLabelSeries
        from mfx_research.p687_sim_walk_forward import SimWalkForwardEvent, _project_labels
        entry = SimHorizonLabelSeries("SIM:A", _clock(0), "B4", "ENTRY_LONG_CANDIDATE",
                                      "OBSERVED", (1, 3), ("COMPLETE", "COMPLETE"),
                                      (Decimal("0.1"), Decimal("0.2")), "a"*64)
        watch = replace(entry, label="W1", role="WATCH_ONLY", signed_mid=(None, None))
        accepted = SimWalkForwardEvent(0, "SIM:A", _clock(0), ("TRAIN",)*2, "TRAIN", "b"*64)
        purged = replace(accepted, fold_index=1, joint_partition="PURGED_TRAIN_BOUNDARY",
                         evidence_sha256="c"*64)
        with patch("mfx_research.p687_sim_walk_forward._horizon_label_series",
                   return_value=(entry, watch)):
            rows = _project_labels(object(), (accepted, purged))
        self.assertEqual(len(rows), 4)
        self.assertEqual(rows[0].signed_mid, entry.signed_mid)
        self.assertTrue(all(r.signed_mid == (None, None) for r in rows[1:]))
        self.assertEqual(tuple(r.label for r in rows), ("B4", "W1", "B4", "W1"))


    def test_p692_disjoint_selection_does_not_prefer_a_later_complete_event(self):
        from decimal import Decimal
        from mfx_research.p687_sim_walk_forward import SimWalkForwardLabel, _select_fold_cohorts
        a = SimWalkForwardLabel(0, "A", _clock(0), "B4", "ENTRY_LONG_CANDIDATE",
                                "OBSERVED", "TRAIN_UNRESOLVED", (None, None), "a"*64)
        b = replace(a, event_id="B", decision=_clock(5), joint_partition="TRAIN",
                    signed_mid=(Decimal("1"), Decimal("2")))
        c = replace(b, event_id="C", decision=_clock(15))
        validation = replace(b, event_id="D", decision=_clock(70), joint_partition="VALIDATION")
        result = _select_fold_cohorts(_plan(), (b, validation, c, a))
        train, test = result
        self.assertEqual(train.selected_ids, ("A", "C"))
        self.assertEqual(train.overlap_excluded_ids, ("B",))
        self.assertEqual(train.jointly_complete_ids, ("C",))
        self.assertEqual(train.unresolved_ids, ("A",))
        self.assertEqual(test.selected_ids, ("D",))
        late = replace(a, joint_partition="PURGED_TRAIN_LATE_KNOWLEDGE")
        self.assertEqual(_select_fold_cohorts(_plan(), (late, b, c, validation)), result)


    def test_p693_counts_are_matched_and_not_trade_returns(self):
        from decimal import Decimal
        from mfx_research.p687_sim_walk_forward import (
            SimWalkForwardLabel, _select_fold_cohorts, _directional_totals)
        a = SimWalkForwardLabel(0, "A", _clock(0), "B4", "ENTRY_LONG_CANDIDATE",
                                "OBSERVED", "TRAIN_UNRESOLVED", (None, None), "a"*64)
        b = replace(a, event_id="B", decision=_clock(15), joint_partition="TRAIN",
                    signed_mid=(Decimal("1"), Decimal("0")))
        c = replace(b, event_id="C", decision=_clock(30), signed_mid=(Decimal("-1"), Decimal("2")))
        rows = (a, b, c)
        totals = _directional_totals(_plan(), rows, _select_fold_cohorts(_plan(), rows))
        train = [r for r in totals if r.partition == "TRAIN"]
        self.assertEqual([(r.selected, r.matched, r.unresolved) for r in train], [(3, 2, 1)]*2)
        self.assertEqual([(r.positive, r.negative, r.flat) for r in train], [(1, 1, 0), (1, 0, 1)])
        self.assertTrue(all(r.matched == 0 for r in totals if r.partition == "VALIDATION"))


    def test_p694_coverage_rejects_reused_validation_and_missing_fold_events(self):
        from mfx_research.p687_sim_walk_forward import SimWalkForwardEvent, _fold_coverage
        a = SimWalkForwardEvent(0, "A", _clock(0), ("TRAIN",)*2, "TRAIN", "a"*64)
        b = replace(a, event_id="B", decision=_clock(70), joint_partition="VALIDATION_UNRESOLVED")
        a2 = replace(a, fold_index=1, joint_partition="OUTSIDE")
        b2 = replace(b, fold_index=1, joint_partition="TRAIN")
        rows = (a, b, a2, b2)
        coverage = _fold_coverage(_plan(), rows)
        self.assertEqual(dict(coverage[0].partition_counts)["VALIDATION_UNRESOLVED"], 1)
        self.assertFalse(coverage[0].nonempty_train_and_validation)
        self.assertEqual([sum(n for _, n in r.partition_counts) for r in coverage], [2, 2])
        with self.assertRaisesRegex(ValueError, "P694_REUSED_VALIDATION"):
            _fold_coverage(_plan(), (*rows[:-1], replace(b2, joint_partition="VALIDATION")))
        with self.assertRaisesRegex(ValueError, "P694_FOLD_EVENT_UNIVERSE"):
            _fold_coverage(_plan(), rows[:-1])


    def test_p695_full_study_rebuild_preserves_22_labels_and_rejects_forgery(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template, point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows, SimRollingEventInputs, replay_planned_rolling_schedule
        from mfx_research.p687_sim_walk_forward import compute_walk_forward_study, verify_walk_forward_study
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        archive, cases, coverage = archive_fixture()
        template = seal_rolling_recipe_template(archive, cases[0], coverage)
        plan = plan_rolling_windows(archive, template, 0, 1, timedelta(hours=1))
        point = point_from_archive_case(cases[0])
        inputs = (SimRollingEventInputs(point.window.event_id, point.window.decision,
                                        point.window.quote, point.terms),)
        receipt = replay_planned_rolling_schedule(archive, template, plan, inputs)
        d = point.window.decision
        m = timedelta(minutes=1)
        profile = SimFixedHorizonProfile((SimForwardHorizon(1), SimForwardHorizon(3)))
        design = SimWalkForwardPlan(profile, (
            SimWalkForwardWindow(d-60*m, d-30*m, d, d+20*m),
            SimWalkForwardWindow(d-60*m, d+20*m, d+30*m, d+50*m),
        ), 0)
        args = (receipt, archive, template, plan, inputs, archive.decision, design)
        study = compute_walk_forward_study(*args)
        self.assertEqual(len(study.labels), 44)
        self.assertEqual(len(study.coverage), 2)
        self.assertFalse(study.market_oos_verified or study.release_ready)
        self.assertEqual(verify_walk_forward_study(study, *args), study)
        with self.assertRaisesRegex(ValueError, "P695_EXACT"):
            verify_walk_forward_study(replace(study, release_ready=True), *args)


    def test_p696_append_fold_matches_full_rebuild_without_revising_prior_semantics(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template, point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows, SimRollingEventInputs, replay_planned_rolling_schedule
        from mfx_research.p687_sim_walk_forward import compute_walk_forward_study, extend_walk_forward_study
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        archive, cases, coverage = archive_fixture()
        template = seal_rolling_recipe_template(archive, cases[0], coverage)
        plan = plan_rolling_windows(archive, template, 0, 1, timedelta(hours=1))
        point = point_from_archive_case(cases[0])
        inputs = (SimRollingEventInputs(point.window.event_id, point.window.decision,
                                        point.window.quote, point.terms),)
        receipt = replay_planned_rolling_schedule(archive, template, plan, inputs)
        d = point.window.decision
        m = timedelta(minutes=1)
        profile = SimFixedHorizonProfile((SimForwardHorizon(1), SimForwardHorizon(3)))
        design = SimWalkForwardPlan(profile, (
            SimWalkForwardWindow(d-60*m, d-30*m, d, d+20*m),
            SimWalkForwardWindow(d-60*m, d+20*m, d+30*m, d+50*m),
        ), 0)
        appended = SimWalkForwardWindow(d-60*m, d+50*m, d+55*m, d+80*m)
        args = (receipt, archive, template, plan, inputs, archive.decision)
        first = compute_walk_forward_study(*args, design)
        full = extend_walk_forward_study(first, *args, design, appended)
        self.assertEqual(full, compute_walk_forward_study(*args,
                         replace(design, windows=(*design.windows, appended))))
        self.assertEqual(full.coverage[:2], first.coverage)
        self.assertNotEqual(full.plan_sha256, first.plan_sha256)
        with self.assertRaisesRegex(ValueError, "P695_EXACT"):
            extend_walk_forward_study(replace(first, market_oos_verified=True), *args, design, appended)
        with self.assertRaises(ValueError):
            extend_walk_forward_study(first, *args, design, design.windows[-1])
