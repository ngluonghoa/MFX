"""Fixed-horizon SIM observation design regressions."""
from dataclasses import replace
from datetime import timedelta
import unittest
from mfx_research.p657_sim_forward_observations import SimForwardHorizon
from mfx_research.p667_sim_multi_horizon_study import SimFixedHorizonProfile


class SimMultiHorizonStudyTests(unittest.TestCase):
    def test_p667_profile_is_bounded_canonical_and_digest_binds_all_declared_horizons(self):
        a,b,c=(SimForwardHorizon(n) for n in (6,12,24))
        p=SimFixedHorizonProfile((a,b,c))
        self.assertEqual(len(p.profile_sha256),64)
        self.assertNotEqual(p.profile_sha256,SimFixedHorizonProfile((a,c)).profile_sha256)
        for invalid in ((a,), (b,a), (a,a), tuple(SimForwardHorizon(i) for i in range(1,10))):
            with self.assertRaises(ValueError):
                SimFixedHorizonProfile(invalid)
        with self.assertRaises(TypeError):
            SimFixedHorizonProfile((a,12))


    def test_p668_all_horizons_share_verified_detector_and_match_independent_schedule(self):
        from unittest.mock import patch
        from mfx_research.p637_sim_rolling_recipe_schedule import seal_rolling_recipe_template,point_from_archive_case
        from mfx_research.p647_sim_rolling_schedule_plan import plan_rolling_windows,SimRollingEventInputs,replay_planned_rolling_schedule,verify_planned_rolling_replay
        from mfx_research.p657_sim_forward_observations import evaluate_planned_forward_schedule
        from mfx_research.p667_sim_multi_horizon_study import evaluate_fixed_horizons
        from test_mfx_p627_sim_m5_archive_replay import archive_fixture
        archive,cases,coverage=archive_fixture()
        template=seal_rolling_recipe_template(archive,cases[0],coverage)
        plan=plan_rolling_windows(archive,template,0,1,timedelta(hours=1))
        point=point_from_archive_case(cases[0])
        inputs=(SimRollingEventInputs(point.window.event_id,point.window.decision,point.window.quote,point.terms),)
        replay=replay_planned_rolling_schedule(archive,template,plan,inputs)
        profile=SimFixedHorizonProfile((SimForwardHorizon(3),SimForwardHorizon(12)))
        args=(replay,archive,template,plan,inputs)
        with patch("mfx_research.p667_sim_multi_horizon_study.verify_planned_rolling_replay",wraps=verify_planned_rolling_replay) as verify:
            result=evaluate_fixed_horizons(*args,profile,archive.decision)
            self.assertEqual(verify.call_count,1)
        expected=tuple(evaluate_planned_forward_schedule(*args,h,archive.decision) for h in profile.horizons)
        self.assertEqual(result.schedules,expected)
        self.assertEqual(tuple(s.events[0].mid.path.status for s in result.schedules),("COMPLETE","PENDING_HORIZON"))
        self.assertFalse(result.market_oos_verified or result.release_ready)
