"""P255: cost stress preserves target and cannot claim market calibration."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
from unittest import TestCase

import test_mfx_p216_structural_sim_fold as f216
from mfx_research.p249_b2s2_sim_profile import read_shared_sim_profile
from mfx_research.p251_shared_structural_fold import run_shared_structural_fold
from mfx_research.p218_sim_monitoring_lifecycle import SimHTFPath
from mfx_research.p252_shared_sim_lifecycle import run_shared_sim_lifecycle
from mfx_research.p255_shared_cost_stress import (
    stress_fixed_targets, verify_fixed_target_stress, validate_shared_sim_lifecycle,
    verify_shared_validation_receipt,
)


class P255Tests(TestCase):
    def setUp(self):
        f = f216.P216StructuralReplayTests()
        f.setUp()
        snaps = (f.a, f.b)
        profile = read_shared_sim_profile()
        inputs = tuple(replace(f216.quote_input(s),
                               max_quote_age=profile.max_quote_age) for s in snaps)
        self.fold = run_shared_structural_fold(
            snaps, inputs, ((), ()), fold_plan=f.plan,
            evaluation_utc=f.b.decision_utc + timedelta(hours=2))
        self.life = run_shared_sim_lifecycle(self.fold, (SimHTFPath((), ()),)*2)
        self.grid = (D("0"), D("0.0001"), D("0.1"))

    def test_adverse_cost_cannot_improve_pass_count(self):
        r = stress_fixed_targets(self.life, self.grid)
        self.assertGreater(r.eligible_count, 0)
        self.assertEqual(r.pass_counts[0], r.eligible_count)
        self.assertEqual(r.pass_counts[-1], 0)
        self.assertEqual(tuple(sorted(r.pass_counts, reverse=True)), r.pass_counts)

    def test_receipt_recomputation(self):
        r = stress_fixed_targets(self.life, self.grid)
        self.assertTrue(verify_fixed_target_stress(r))
        with self.assertRaisesRegex(ValueError, "RECEIPT_DRIFT"):
            verify_fixed_target_stress(replace(r, eligible_count=r.eligible_count+1))

    def test_grid_rejects_optimistic_or_ambiguous_scenarios(self):
        for grid in ((D("0"), D("-1")), (D("1"), D("2")),
                     (D("0"), D("0")), (D("0"), D("NaN")), (D("0"), 1)):
            with self.assertRaisesRegex(ValueError, "ADVERSE_FEE_GRID"):
                stress_fixed_targets(self.life, grid)

    def test_public_scope(self):
        s = stress_fixed_targets(self.life, self.grid).public_summary()
        self.assertEqual(s["action"], "NO_SIGNAL")
        for k in ("calibrated", "historical_oos_qualified", "performance_computed",
                  "may_publish_buy_sell", "may_trade"):
            self.assertFalse(s[k])

    def test_p344_cost_stress_distinguishes_train_test_and_purged(self):
        r = stress_fixed_targets(self.life, self.grid)
        self.assertEqual(r.split_eligible_counts, (1, 1, 0))
        self.assertEqual(r.split_pass_counts[0][0], 1)
        self.assertEqual(r.split_pass_counts[1][0], 1)
        self.assertEqual(r.split_pass_counts[2], (0, 0, 0))
        self.assertEqual(tuple(map(sum, zip(*r.split_pass_counts))), r.pass_counts)
        source = self.fold.receipt
        plan = replace(source.fold_plan, train_end=source.audit.prior.replay.steps[0]
                       .snapshot.decision_utc+timedelta(minutes=10))
        fold = run_shared_structural_fold(
            tuple(s.snapshot for s in source.audit.prior.replay.steps),
            source.inputs, source.audit.paths, fold_plan=plan,
            evaluation_utc=source.audit.evaluation_utc)
        life = run_shared_sim_lifecycle(fold, (SimHTFPath((), ()),)*2)
        stress = stress_fixed_targets(life, self.grid)
        self.assertEqual(stress.split_eligible_counts, (0, 1, 1))
        self.assertEqual(stress.public_summary()["cost_stress_by_fold"]["excluded"]
                         ["structural_plans_checked"], 1)

    def test_p347_integrated_validation_is_recomputable_and_redacted(self):
        report = validate_shared_sim_lifecycle(self.life, self.grid)
        self.assertTrue(verify_shared_validation_receipt(report))
        self.assertGreater(report.frozen_source_slots, 0)
        self.assertEqual((report.train.planned, report.test.planned), (1, 1))
        self.assertEqual((report.disjoint_train.scenarios.unresolved,
                          report.disjoint_test.scenarios.unresolved), (1, 1))
        for bad in (replace(report, frozen_source_slots=0),
                    replace(report, test=replace(report.test, retained=1))):
            with self.assertRaisesRegex(ValueError, "P347_VALIDATION_RECEIPT_DRIFT"):
                verify_shared_validation_receipt(bad)
        public = report.public_summary()
        self.assertEqual(public["action"], "NO_SIGNAL")
        self.assertFalse(public["historical_oos_qualified"])
        self.assertFalse(public["may_publish_buy_sell"])
        self.assertNotIn("mean_r", str(public))
        self.assertNotIn("selected_indices", str(public))
        self.assertEqual(public["cost_stress_by_fold"]["test"]["structural_plans_checked"], 1)
