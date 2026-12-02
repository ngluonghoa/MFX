"""Exact coherent SIM source construction and derived evaluation regressions."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
import unittest

from forex_trading.market_data import Timeframe
from mfx_research.p547_sim_common_event import SimEventPacket
from test_mfx_p506_sim_exhaustion_protection import bar, T


def source(count=16):
    rows = tuple(bar(Timeframe.M15, T+timedelta(minutes=15*(i+1)),
                     "1.120", "1.100", "1.110") for i in range(count))
    return SimEventPacket("SIM:SOURCE", rows[-1].key.bar_end_utc, rows)


class SimCoherentEventTests(unittest.TestCase):
    def test_p597_source_seal_requires_contiguous_m15_only_and_exact_clock(self):
        from mfx_research.p597_sim_coherent_event import seal_m15_event
        p = source()
        self.assertEqual(seal_m15_event(replace(p, bars=p.bars[::-1])), seal_m15_event(p))
        with self.assertRaisesRegex(ValueError, "P019_MISSING"):
            seal_m15_event(replace(p, bars=p.bars[:1]+p.bars[2:]))
        parent = bar(Timeframe.H1, T+timedelta(hours=1), "1.120", "1.100", "1.110")
        with self.assertRaisesRegex(ValueError, "P597_ONLY"):
            seal_m15_event(replace(p, bars=p.bars+(parent,)))
        with self.assertRaises(ValueError):
            seal_m15_event(replace(p, decision=p.decision-timedelta(seconds=1)))
