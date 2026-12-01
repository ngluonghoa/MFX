"""Offline protective role and position fixtures; no real account data."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import unittest

from mfx_research.p495_sim_position_protection import SimOpenProtectionPosition,observe_sim_protection_role

D=Decimal
T=datetime(2026,11,10,0,tzinfo=timezone.utc)


def position():
    return SimOpenProtectionPosition("SIM:POSITION","SIM:EURUSD","LONG",T,T,D("1.100"),D("1.200"))


class SimPositionProtectionTests(unittest.TestCase):
    def test_p495_protection_role_requires_causal_matching_sim_position_and_never_exit(self):
        p=position()
        empty=observe_sim_protection_role("S3",None,T)
        self.assertFalse(empty.research_position_present)
        a=observe_sim_protection_role("S3",p,T)
        self.assertTrue(a.research_position_present)
        self.assertFalse(a.verified_real_position or a.may_auto_exit or a.may_open_position)
        self.assertEqual(a.action,"NO_SIGNAL")
        short=replace(p,side="SHORT",entry_price=D("1.200"),planned_target=D("1.100"))
        self.assertTrue(observe_sim_protection_role("FX-B10",short,T).research_position_present)
        with self.assertRaisesRegex(ValueError,"POSITION_SIDE"):
            observe_sim_protection_role("FX-B10",p,T)
        with self.assertRaisesRegex(ValueError,"POSITION_SIDE"):
            observe_sim_protection_role("S3",replace(p,known_at=T+timedelta(seconds=1)),T)
        with self.assertRaises(ValueError):
            replace(p,instrument="EURUSD")
        with self.assertRaises(TypeError):
            observe_sim_protection_role("S3",True,T)
        with self.assertRaises(ValueError):
            observe_sim_protection_role("B1",p,T)
