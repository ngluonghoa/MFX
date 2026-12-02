"""Planner tests on actual MFX synthetic recipe fixtures."""
from dataclasses import replace
from datetime import timedelta
import unittest

from mfx_research.p647_sim_rolling_schedule_plan import family_clock_stride
from test_mfx_p627_sim_m5_archive_replay import archive_fixture


class SimRollingSchedulePlanTests(unittest.TestCase):
    def test_p647_family_clock_stride_matches_actual_eleven_adapter_cutoff_grids(self):
        from test_mfx_p617_sim_auto_parent_plan import full_catalog_fixture
        _,recipes=full_catalog_fixture()
        expected={"E01":1440,"E02":15,"E03":60,"E04":60,"E05":60,
                  "E06":240,"E07":1440,"E08":240,"P01":1440,"P02":60,"P03":1440}
        self.assertEqual({r.pair_id:family_clock_stride(r)//timedelta(minutes=1) for r in recipes},expected)
        with self.assertRaisesRegex(ValueError,"P647_FAMILY_CLOCK_SHAPE"):
            family_clock_stride(replace(recipes[0],pair_id="E03"))
