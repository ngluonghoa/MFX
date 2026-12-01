"""P252: freeze actual structural risk and lifecycle to one profile."""
from dataclasses import replace
from datetime import timedelta
from unittest import TestCase

from mfx_research.p218_sim_monitoring_lifecycle import (
    SimHTFPath, evaluate_sim_monitoring_lifecycle,
)
from mfx_research.p249_b2s2_sim_profile import read_shared_sim_profile
from mfx_research.p251_shared_structural_fold import run_shared_structural_fold
from mfx_research.p252_shared_sim_lifecycle import (
    run_shared_sim_lifecycle, verify_shared_sim_lifecycle, summarize_shared_lifecycle,
    select_disjoint_shared_cohorts, _disjoint_window_indices,
)
import test_mfx_p216_structural_sim_fold as fixture216
from test_mfx_p167_option_b_v2_exit_touch_audit import make_bar


class P252Tests(TestCase):
    def setUp(self):
        f = fixture216.P216StructuralReplayTests()
        f.setUp()
        self.p = read_shared_sim_profile()
        self.snaps = (f.a, f.b)
        self.inputs = tuple(replace(fixture216.quote_input(s),
                                    max_quote_age=self.p.max_quote_age)
                            for s in self.snaps)
        self.plan = f.plan
        self.now = f.b.decision_utc+timedelta(hours=2)

    def fold(self, paths=((), ()), inputs=None):
        return run_shared_structural_fold(
            self.snaps, self.inputs if inputs is None else inputs, paths,
            fold_plan=self.plan, evaluation_utc=self.now,
        )

    def test_shared_lifecycle_matches_existing_engine(self):
        f = self.fold()
        paths = (SimHTFPath((), ()),)*2
        r = run_shared_sim_lifecycle(f, paths)
        self.assertEqual(r.monitoring, evaluate_sim_monitoring_lifecycle(
            f.receipt, paths, policy=self.p.monitoring))
        self.assertTrue(verify_shared_sim_lifecycle(r))

    def test_accepted_plans_use_trigger_close_plus_four_slots(self):
        f = self.fold()
        paths = []
        for s, p in zip(self.snaps, f.receipt.structural):
            self.assertIsNotNone(p.planned_exits)
            b = make_bar(s)
            e = p.planned_exits
            paths.append((replace(b, low=min(e.stop_price, e.target_price, b.low),
                                  high=max(e.stop_price, e.target_price, b.high)),))
        r = run_shared_sim_lifecycle(self.fold(tuple(paths)), (SimHTFPath((), ()),)*2)
        for row, s in zip(r.monitoring.train+r.monitoring.test, self.snaps):
            self.assertEqual(row.expiry_utc, s.bars.trigger_m15[-1].key.bar_end_utc+
                             timedelta(hours=1))
            self.assertEqual(row.state, "TOUCH_STRICTLY_BEFORE_MONITORING_CUTOFF")
            self.assertIsNotNone(row.lower_r)

    def test_missing_quotes_never_create_monitoring_scenario(self):
        r = run_shared_sim_lifecycle(self.fold(inputs=(None, None)),
                                     (SimHTFPath((), ()),)*2)
        self.assertTrue(all(x.state == "NO_ACCEPTED_PLAN"
                            for x in r.monitoring.train+r.monitoring.test))

    def test_forged_expiry_or_profile_rejected(self):
        r = run_shared_sim_lifecycle(self.fold(), (SimHTFPath((), ()),)*2)
        for v in (replace(r, profile_sha256="0"*64),
                  replace(r, monitoring=replace(r.monitoring, policy=replace(
                      r.monitoring.policy, expiry_m15_slots=3)))):
            with self.assertRaisesRegex(ValueError, "DRIFT"):
                verify_shared_sim_lifecycle(v)

    def test_tampered_monitoring_outcome_rejected(self):
        r = run_shared_sim_lifecycle(self.fold(), (SimHTFPath((), ()),)*2)
        with self.assertRaisesRegex(ValueError, "DRIFT"):
            verify_shared_sim_lifecycle(replace(
                r, monitoring=replace(r.monitoring, train=())))

    def test_no_performance_or_persistent_event_claim(self):
        r = run_shared_sim_lifecycle(self.fold(), (SimHTFPath((), ()),)*2)
        d = r.public_summary()
        self.assertEqual(d["expiry_m15_slots"], 4)
        self.assertEqual(d["action"], "NO_SIGNAL")
        for key in ("actual_fill_verified", "realized_profit_verified",
                    "historical_oos_qualified", "persistent_idempotence_verified",
                    "may_publish_buy_sell", "may_trade"):
            self.assertFalse(d[key])

    def test_p345_conditional_statistics_exclude_unresolved_without_zero_fill(self):
        from fractions import Fraction
        f = self.fold()
        s = self.snaps[0]
        e = f.receipt.structural[0].planned_exits
        b = make_bar(s)
        both = replace(b, low=min(e.stop_price, e.target_price, b.low),
                       high=max(e.stop_price, e.target_price, b.high))
        life = run_shared_sim_lifecycle(self.fold(((both,), ())),
                                       (SimHTFPath((), ()),)*2)
        train, test = summarize_shared_lifecycle(life)
        self.assertEqual((train.planned, train.retained, train.sign_uncertain), (1, 1, 1))
        self.assertEqual(train.conditional_subset_lower_mean_r, Fraction(-1))
        self.assertGreater(train.conditional_subset_upper_mean_r, 0)
        self.assertEqual((test.planned, test.retained, test.unresolved), (1, 0, 1))
        self.assertIsNone(test.conditional_subset_lower_mean_r)
        self.assertNotIn("mean_r", str(train.public_counts()))
        self.assertFalse(train.public_counts()["realized_performance_verified"])

    def test_p346_disjoint_selection_reserves_full_horizon(self):
        start = self.snaps[0].decision_utc
        times = tuple((i, start+timedelta(minutes=m),
                       start+timedelta(minutes=m+60))
                      for i, m in enumerate((0, 30, 60, 90, 120)))
        self.assertEqual(_disjoint_window_indices(times), ((0, 2, 4), (1, 3)))
        with self.assertRaisesRegex(ValueError, "P346_INVALID_CHRONOLOGICAL_HORIZON"):
            _disjoint_window_indices((times[1], times[0]))

    def test_p346_unresolved_plans_remain_in_disjoint_cohorts(self):
        life = run_shared_sim_lifecycle(self.fold(), (SimHTFPath((), ()),)*2)
        train, test = select_disjoint_shared_cohorts(life)
        self.assertEqual(train.selected_indices, (0,))
        self.assertEqual(test.selected_indices, (1,))
        for cohort in (train, test):
            self.assertEqual(cohort.overlap_excluded_indices, ())
            self.assertEqual(cohort.scenarios.unresolved, 1)
            self.assertFalse(cohort.public_counts()["statistical_independence_proven"])
