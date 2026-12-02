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
