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


    def test_p598_materialized_parent_binds_exact_children_and_latest_availability(self):
        from mfx_research.p597_sim_coherent_event import derive_sim_parent_bar
        from mfx_research.p587_sim_event_aggregation import aggregate_m15_event_window
        p = source()
        late = replace(p.bars[3], observation=replace(p.bars[3].observation,
                       retrieved_at_utc=p.bars[3].key.bar_end_utc+timedelta(seconds=1)))
        p = replace(p, bars=p.bars[:3]+(late,)+p.bars[4:])
        b = derive_sim_parent_bar(p, Timeframe.H1, T)
        w = aggregate_m15_event_window(p, Timeframe.H1, T, p.decision)
        self.assertEqual((b.open,b.high,b.low,b.close), (w.open,w.high,w.low,w.close))
        self.assertEqual(b.observation.raw_sha256, w.child_sha256)
        self.assertEqual(b.first_known_utc, late.observation.retrieved_at_utc)
        self.assertEqual(b.observation.license_scope_claim, "SYNTHETIC_ONLY")
        with self.assertRaisesRegex(ValueError, "P598_COMPLETE"):
            derive_sim_parent_bar(p, Timeframe.H1, T+timedelta(hours=4))


    def test_p599_explicit_independent_parent_windows_reject_duplicates_and_off_grid(self):
        from mfx_research.p597_sim_coherent_event import SimParentWindow, SimParentBuildPlan
        h1 = SimParentWindow(Timeframe.H1,T,T+timedelta(hours=4))
        h4 = SimParentWindow(Timeframe.H4,T,T+timedelta(hours=4))
        self.assertEqual(h1.count,4)
        self.assertEqual(SimParentBuildPlan((h1,h4)).windows,(h1,h4))
        for rows in ((h4,h1),(h1,h1),()):
            with self.assertRaises(ValueError):
                SimParentBuildPlan(rows)
        with self.assertRaises(ValueError):
            SimParentWindow(Timeframe.H1,T+timedelta(minutes=15),T+timedelta(hours=1))
