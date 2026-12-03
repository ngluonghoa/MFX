"""Regression tests for cross-fold validation accounting (synthetic only)."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest

from mfx_research.p687_sim_walk_forward import (
    SimWalkForwardEvent, SimWalkForwardLabel, SimWalkForwardCohort,
)
from test_mfx_p687_sim_walk_forward import _plan
from mfx_research import p697_sim_walk_validation_report as report


def _clock(minutes):
    return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=minutes)


def _event(fold, identity, minute, state="VALIDATION"):
    return SimWalkForwardEvent(fold, identity, _clock(minute), (state,)*2, state, "a"*64)


class TestValidationReport(unittest.TestCase):
    def test_p697_validation_census_keeps_purged_rows_and_rejects_duplicate_identity(self):
        a = _event(0, "A", 70)
        b = _event(1, "B", 145, "PURGED_VALIDATION_BOUNDARY")
        c = _event(0, "C", 90, "VALIDATION_UNRESOLVED")
        rows = report._validation_events(_plan(), (b, c, a))
        self.assertEqual([(r.fold_index, r.event_id, r.partition) for r in rows],
                         [(0, "A", "VALIDATION"), (0, "C", "VALIDATION_UNRESOLVED"),
                          (1, "B", "PURGED_VALIDATION_BOUNDARY")])
        with self.assertRaises(ValueError):
            report._validation_events(_plan(), (a, replace(b, event_id="A")))
        with self.assertRaises(ValueError):
            report._validation_events(_plan(), (replace(a, decision=_clock(60)),))

    def test_p698_validation_labels_preserve_missing_roles_and_deny_ineligible_mid(self):
        events = report._validation_events(_plan(), (_event(0, "A", 70), _event(1, "B", 120)))
        a = SimWalkForwardLabel(0, "A", _clock(70), "B4", "ENTRY_LONG_CANDIDATE",
                                "OBSERVED", "VALIDATION", (Decimal("1"), Decimal("0")), "a"*64)
        b = replace(a, fold_index=1, event_id="B", decision=_clock(120),
                    label="W1", role="WATCH_ONLY", signed_mid=(None, None))
        self.assertEqual([r.label for r in report._validation_labels(events, (b, a), 2)],
                         ["B4", "W1"])
        with self.assertRaises(ValueError):
            report._validation_labels(events, (a,), 2)
        with self.assertRaises(ValueError):
            report._validation_labels(events, (a, replace(b, signed_mid=a.signed_mid)), 2)

    def test_p699_cohort_keeps_earliest_unresolved_and_rejects_outcome_reselection(self):
        a = report.SimValidationLabel(0, "A", _clock(70), "B4", "ENTRY_LONG_CANDIDATE",
                                      "OBSERVED", "VALIDATION_UNRESOLVED", (None, None))
        b = replace(a, event_id="B", decision=_clock(75), partition="VALIDATION",
                    signed_mid=(Decimal("1"), Decimal("2")))
        c = replace(b, event_id="C", decision=_clock(85))
        cohort = SimWalkForwardCohort(0, "B4", a.role, "VALIDATION", ("A", "C"),
                                      ("B",), ("C",), ("A",))
        rows = report._validation_cohorts(_plan(), (c, b, a), (cohort,))
        self.assertEqual(rows[0].unresolved, ("A",))
        with self.assertRaises(ValueError):
            report._validation_cohorts(_plan(), (a, b, c), (replace(cohort, selected_ids=("B",)),))

    def test_p700_pooled_counts_preserve_fold_denominators_and_reject_nonconservation(self):
        a = report.SimValidationFoldCount(0, "B4", "ENTRY_LONG_CANDIDATE", 3, 3, 2, 1, 1, 0, 1)
        b = replace(a, fold_index=1, selected=4, matched=3, positive=0, negative=3, flat=0)
        row, = report._pool_counts((b, a))
        self.assertEqual((row.selected, row.matched, row.unresolved,
                          row.positive, row.negative, row.flat, row.supported_folds),
                         (7, 5, 2, 1, 3, 1, 2))
        with self.assertRaises(ValueError):
            report._pool_counts((a, replace(b, positive=1)))
        with self.assertRaises(ValueError):
            report._pool_counts((a, a))

    def test_p701_macro_and_pooled_positive_fractions_are_distinct_and_exact(self):
        a = report.SimValidationFoldCount(0, "B4", "ENTRY_LONG_CANDIDATE", 3, 1, 1, 0, 1, 0, 0)
        b = replace(a, fold_index=1, selected=3, matched=3, positive=0, negative=3)
        summary, = report._fraction_summaries(_plan(), (a, b), report._pool_counts((a, b)))
        self.assertEqual(summary.pooled_positive, report.SimValidationFraction(1, 4))
        self.assertEqual(summary.equal_fold_positive, report.SimValidationFraction(1, 2))
        empty = replace(a, selected=1, matched=0, unresolved=1, positive=0)
        summary, = report._fraction_summaries(_plan(), (empty,), report._pool_counts((empty,)))
        self.assertIsNone(summary.equal_fold_positive)
        self.assertEqual(summary.unsupported_fold_ids, (0, 1))

    def test_p702_unresolved_bounds_include_all_selected_not_only_complete_events(self):
        row = report.SimValidationPooledCount("B4", "ENTRY_LONG_CANDIDATE", 3, 5, 3, 2, 1, 1, 1, 1)
        bounds, = report._unresolved_bounds((row,))
        self.assertEqual(bounds.minimum_positive, report.SimValidationFraction(1, 5))
        self.assertEqual(bounds.maximum_positive, report.SimValidationFraction(3, 5))
        self.assertIn("NOT_CONFIDENCE", bounds.interpretation)
        empty, = report._unresolved_bounds((replace(row, selected=0, matched=0, unresolved=0,
                                                   positive=0, negative=0, flat=0),))
        self.assertIsNone(empty.minimum_positive)
        self.assertIsNone(empty.maximum_positive)

    def test_p703_fold_direction_keeps_unsupported_and_tied_distinct(self):
        a = report.SimValidationFoldCount(0, "B4", "ENTRY_LONG_CANDIDATE", 3, 2, 2, 0, 1, 1, 0)
        b = replace(a, fold_index=1, matched=0, unresolved=2, positive=0, negative=0)
        row, = report._fold_direction(_plan(), (a, b), report._pool_counts((a, b)))
        self.assertEqual((row.favorable, row.unfavorable, row.tied, row.unsupported),
                         ((), (), (0,), (1,)))

    def test_p704_label_coverage_distinguishes_absence_and_present_nonentry(self):
        events = report._validation_events(_plan(), (_event(0, "A", 70), _event(1, "B", 120)))
        a = SimWalkForwardLabel(0, "A", _clock(70), "B4", "ENTRY_LONG_CANDIDATE",
                                "OBSERVED", "VALIDATION", (Decimal("1"), Decimal("0")), "a"*64)
        b = replace(a, fold_index=1, event_id="B", decision=_clock(120),
                    label="W1", role="WATCH_ONLY", signed_mid=(None, None))
        labels = report._validation_labels(events, (a, b), 2)
        rows = report._label_coverage(events, labels, (a, b))
        self.assertEqual([(r.label, r.present, r.absent, r.observed) for r in rows],
                         [("B4", 1, 1, 1), ("W1", 1, 1, 1)])
        self.assertEqual(sum(n for _, n in rows[0].partition_counts), 1)

    def _real_fixture(self):
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template, point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows, SimRollingEventInputs, replay_planned_rolling_schedule
        from mfx_research.p687_sim_walk_forward import compute_walk_forward_study, SimWalkForwardPlan, SimWalkForwardWindow
        from mfx_research.p657_sim_forward_observations import SimForwardHorizon
        from mfx_research.p667_sim_multi_horizon_study import SimFixedHorizonProfile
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
        args = (receipt, archive, template, plan, inputs, archive.decision)
        return compute_walk_forward_study(*args, design), args, design, SimWalkForwardWindow(
            d-60*m, d+50*m, d+55*m, d+80*m)

    def test_p705_verified_report_preserves_real_sim_labels_and_rejects_forgery(self):
        study, args, design, _ = self._real_fixture()
        result = report.compute_validation_report(study, *args, design)
        self.assertEqual(len(result.events), 1)
        self.assertEqual(len(result.coverage), 22)
        self.assertEqual(report.verify_validation_report(result, study, *args, design), result)
        self.assertFalse(result.market_oos_verified or result.release_ready)
        with self.assertRaisesRegex(ValueError, "P705_EXACT"):
            report.verify_validation_report(replace(result, release_ready=True), study, *args, design)

    def test_p706_append_preserves_prior_validation_and_matches_full_rebuild(self):
        from mfx_research.p687_sim_walk_forward import extend_walk_forward_study
        study, args, design, appended = self._real_fixture()
        prior = report.compute_validation_report(study, *args, design)
        result = report.extend_validation_report(prior, study, *args, design, appended)
        extended = extend_walk_forward_study(study, *args, design, appended)
        self.assertEqual(result, report.compute_validation_report(
            extended, *args, replace(design, windows=(*design.windows, appended))))
        self.assertEqual(prior.events, result.events)
        self.assertNotEqual(prior.plan_sha256, result.plan_sha256)
        with self.assertRaisesRegex(ValueError, "P705_EXACT"):
            report.extend_validation_report(replace(prior, market_oos_verified=True),
                                             study, *args, design, appended)
