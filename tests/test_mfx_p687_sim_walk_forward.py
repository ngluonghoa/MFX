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
