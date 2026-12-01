"""Hermetic S8/FX-B11 exhaustion role and simulated position regressions."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import unittest

from mfx_research.p495_sim_position_protection import SimOpenProtectionPosition
from mfx_research.p506_sim_exhaustion_protection import observe_sim_exhaustion_role

D=Decimal
T=datetime(2026,11,10,0,tzinfo=timezone.utc)


class SimExhaustionProtectionTests(unittest.TestCase):
    def test_p506_exhaustion_role_never_enters_or_exits_actual_positions(self):
        p=SimOpenProtectionPosition("SIM:EXHAUST","SIM:EURUSD","LONG",T,T,D("1.100"),D("1.200"))
        a=observe_sim_exhaustion_role("S8",p,T)
        self.assertTrue(a.research_position_present)
        self.assertFalse(a.may_open_position or a.may_auto_exit or a.verified_real_position)
        self.assertEqual(a.action,"NO_SIGNAL")
        self.assertFalse(observe_sim_exhaustion_role("S8",None,T).research_position_present)
        short=replace(p,side="SHORT",entry_price=D("1.200"),planned_target=D("1.100"))
        self.assertTrue(observe_sim_exhaustion_role("FX-B11",short,T).research_position_present)
        with self.assertRaisesRegex(ValueError,"POSITION_SIDE"):
            observe_sim_exhaustion_role("FX-B11",p,T)
        with self.assertRaisesRegex(ValueError,"POSITION_SIDE"):
            observe_sim_exhaustion_role("S8",replace(p,known_at=T+timedelta(seconds=1)),T)
        with self.assertRaisesRegex(ValueError,"ONLY_EXHAUSTION"):
            observe_sim_exhaustion_role("S3",p,T)
        with self.assertRaises(TypeError):
            observe_sim_exhaustion_role("S8",True,T)
