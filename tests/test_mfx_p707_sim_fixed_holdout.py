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
