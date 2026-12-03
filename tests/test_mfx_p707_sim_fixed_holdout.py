"""Synthetic holdout isolation regression tests."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import unittest

from mfx_research import p707_sim_fixed_holdout as holdout
from test_mfx_p687_sim_walk_forward import _plan


def _clock(minutes):
    return datetime(2026, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=minutes)


class TestFixedHoldout(unittest.TestCase):
    def test_p707_window_requires_forward_embargo_and_fixed_horizon_capacity(self):
        w = holdout.SimHoldoutWindow(_clock(160), _clock(170), _clock(200))
        holdout._check_design(w, _plan())
        self.assertNotEqual(w.window_sha256, replace(w, end=_clock(205)).window_sha256)
        for invalid in (replace(w, frozen_at=_clock(155)), replace(w, start=_clock(165)),
                        replace(w, end=_clock(185))):
            with self.assertRaises(ValueError):
                holdout._check_design(invalid, _plan())
        with self.assertRaises(ValueError):
            replace(w, start=w.frozen_at)

    def test_p708_development_archive_is_bound_to_freeze_and_cannot_include_future_rows(self):
        from test_mfx_p607_sim_m5_source import m5_source
        raw = m5_source(12)
        w = holdout.SimHoldoutWindow(raw.decision, raw.decision+timedelta(minutes=5),
                                     raw.decision+timedelta(hours=1))
        self.assertEqual(len(holdout._development_archive(w, raw, raw.decision)), 64)
        with self.assertRaisesRegex(ValueError, "P708_EXACT"):
            holdout._development_archive(w, m5_source(13), raw.decision)
        with self.assertRaisesRegex(ValueError, "P708_EXACT"):
            holdout._development_archive(w, raw, raw.decision-timedelta(minutes=5))

    def test_p709_holdout_indices_keep_original_phase_without_selecting_events(self):
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows
        archive, cases, profile = archive_fixture()
        template = seal_rolling_recipe_template(archive, cases[0], profile)
        plan = plan_rolling_windows(archive, template, 0, 1, timedelta(hours=1))
        d = plan.cadence.anchor
        window = holdout.SimHoldoutWindow(d+timedelta(minutes=30), d+timedelta(minutes=45),
                                          d+timedelta(minutes=180))
        self.assertEqual(holdout._holdout_indices(window, plan), (1, 2))
        with self.assertRaisesRegex(ValueError, "P709_NONEMPTY"):
            holdout._holdout_indices(replace(window, end=d+timedelta(minutes=60)), plan)

    def _development(self):
        from test_mfx_p697_sim_walk_validation_report import TestValidationReport
        from mfx_research.p687_sim_walk_forward import compute_walk_forward_study
        from mfx_research.p697_sim_walk_validation_report import compute_validation_report
        _, args, old_design, _ = TestValidationReport()._real_fixture()
        d = args[3].cadence.anchor
        m = timedelta(minutes=1)
        design = replace(old_design, windows=(
            holdout.SimWalkForwardWindow(d-90*m, d-60*m, d-55*m, d-35*m),
            holdout.SimWalkForwardWindow(d-90*m, d-30*m, d-20*m, d+20*m)))
        study = compute_walk_forward_study(*args, design)
        report = compute_validation_report(study, *args, design)
        w = holdout.SimHoldoutWindow(args[5], d+45*m, d+90*m)
        return w, report, study, args, design

    def test_p710_seal_binds_verified_development_report_and_future_indices(self):
        w, report, study, args, design = self._development()
        freeze = holdout.seal_holdout_freeze(w, report, study, *args, design)
        self.assertEqual((freeze.first_index, freeze.event_count), (1, 1))
        self.assertEqual(freeze.development_report_sha256, report.receipt_sha256)
        self.assertFalse(freeze.human_nonexposure_verified or freeze.market_oos_verified)
        with self.assertRaises(ValueError):
            holdout.seal_holdout_freeze(w, replace(report, release_ready=True), study, *args, design)

    def test_p711_freeze_rebuild_rejects_changed_inventory_and_nonexposure_claim(self):
        w, report, study, args, design = self._development()
        freeze = holdout.seal_holdout_freeze(w, report, study, *args, design)
        for forged in (replace(freeze, first_index=2),
                       replace(freeze, human_nonexposure_verified=True)):
            with self.assertRaisesRegex(ValueError, "P711_EXACT"):
                holdout.verify_holdout_freeze(forged, w, report, study, *args, design)

    def test_p712_holdout_archive_requires_exact_cutoff_and_preserves_raw_prefix(self):
        from test_mfx_p607_sim_m5_source import m5_source
        old, later = m5_source(12), m5_source(24)
        w = holdout.SimHoldoutWindow(old.decision, old.decision+timedelta(minutes=5), later.decision)
        self.assertEqual(len(holdout._holdout_archive(w, old, later)), 64)
        with self.assertRaisesRegex(ValueError, "P712_FIXED"):
            holdout._holdout_archive(w, old, m5_source(25))
        first = replace(later.bars[0], high=later.bars[0].high+later.bars[0].high)
        with self.assertRaises(ValueError):
            holdout._holdout_archive(w, old, replace(later, bars=(first,)+later.bars[1:]))

    def test_p713_rebuilt_holdout_schedule_preserves_phase_and_disjoint_ids(self):
        from test_mfx_p607_sim_m5_source import m5_source
        w, report, study, args, design = self._development()
        freeze = holdout.seal_holdout_freeze(w, report, study, *args, design)
        plan = holdout._holdout_plan(freeze, m5_source(318), args[2], args[3])
        self.assertEqual(len(plan.windows), 1)
        self.assertEqual(plan.windows[0].decision, args[3].cadence.anchor+timedelta(hours=1))
        self.assertNotEqual(plan.windows[0].event_id, args[3].windows[0].event_id)
        with self.assertRaises(ValueError):
            holdout._holdout_plan(replace(freeze, first_index=0), m5_source(318),
                                  args[2], args[3])

    def test_p714_holdout_design_cannot_change_development_folds_or_horizons(self):
        w, report, study, args, design = self._development()
        freeze = holdout.seal_holdout_freeze(w, report, study, *args, design)
        extended = holdout._holdout_design(freeze, design)
        self.assertEqual(extended.windows[:-1], design.windows)
        self.assertEqual(extended.profile, design.profile)
        self.assertEqual(extended.windows[-1].train_end, w.frozen_at)
        with self.assertRaisesRegex(ValueError, "P714_DEVELOPMENT"):
            holdout._holdout_design(freeze, replace(design, embargo_m5=1))

    def _later_inputs(self, freeze, args):
        from test_mfx_p607_sim_m5_source import m5_source
        from mfx_research.p647_sim_rolling_schedule_plan import SimRollingEventInputs
        later = m5_source(318)
        plan = holdout._holdout_plan(freeze, later, args[2], args[3])
        return later, tuple(SimRollingEventInputs(w.event_id, w.decision, None, args[4][0].terms)
                            for w in plan.windows)

    def test_p715_actual_holdout_has_only_future_validation_and_never_pools_development(self):
        w, report, study, args, design = self._development()
        freeze = holdout.seal_holdout_freeze(w, report, study, *args, design)
        later, inputs = self._later_inputs(freeze, args)
        result = holdout.compute_holdout_evidence(freeze, w, report, study, *args, design, later, inputs)
        self.assertEqual(result.development_report, report)
        self.assertEqual(len(result.holdout_report.events), 1)
        self.assertEqual(result.holdout_report.events[0].fold_index, len(design.windows))
        self.assertEqual(result.action, "NO_SIGNAL")
        self.assertFalse(result.human_nonexposure_verified or result.release_ready)

    def test_p716_exact_holdout_rebuild_rejects_forged_report_and_market_authority(self):
        w, report, study, args, design = self._development()
        freeze = holdout.seal_holdout_freeze(w, report, study, *args, design)
        later, inputs = self._later_inputs(freeze, args)
        evidence = holdout.compute_holdout_evidence(freeze, w, report, study, *args,
                                                   design, later, inputs)
        self.assertEqual(holdout.verify_holdout_evidence(evidence, freeze, w, report, study,
                         *args, design, later, inputs), evidence)
        forged = replace(evidence, market_oos_verified=True)
        with self.assertRaisesRegex(ValueError, "P716_EXACT"):
            holdout.verify_holdout_evidence(forged, freeze, w, report, study, *args,
                                           design, later, inputs)
