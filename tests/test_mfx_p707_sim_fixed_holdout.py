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
