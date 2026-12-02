"""Recipe-driven exact coherent parent planning and replay regressions."""
from dataclasses import replace
from datetime import timedelta
import unittest

from forex_trading.market_data import Timeframe
from mfx_research.p617_sim_auto_parent_plan import plan_all_complete_parents
from test_mfx_p597_sim_coherent_event import source, source_recipe_fixture, T


class SimAutoParentPlanTests(unittest.TestCase):
    def test_p617_automatic_complete_parent_grid_excludes_partial_boundary_windows(self):
        p=source(100)
        plan=plan_all_complete_parents(p)
        self.assertEqual(tuple((w.target,w.count) for w in plan.windows),
                         ((Timeframe.D1,1),(Timeframe.H1,25),(Timeframe.H4,6)))
        truncated=replace(p,bars=p.bars[1:-1])
        partial=plan_all_complete_parents(truncated)
        self.assertEqual(tuple((w.target,w.count) for w in partial.windows),
                         ((Timeframe.H1,23),(Timeframe.H4,5)))
        self.assertTrue(all(w.start>=truncated.bars[0].key.bar_start_utc
                            and w.end<=truncated.bars[-1].key.bar_end_utc for w in partial.windows))
        with self.assertRaises(ValueError):
            plan_all_complete_parents(source(2))


    def test_p618_actual_detector_demands_preserve_family_case_and_exact_distinct_slots(self):
        from mfx_research.p617_sim_auto_parent_plan import inspect_family_parent_demands
        from mfx_research.p597_sim_coherent_event import build_coherent_sim_event
        from mfx_research.p577_derived_event_history import DerivedRecipeEvent
        e=source_recipe_fixture()
        built=build_coherent_sim_event(e.source,plan_all_complete_parents(e.source))
        event=DerivedRecipeEvent(built.packet,e.recipes)
        demands=inspect_family_parent_demands(event)
        self.assertEqual(tuple(d.pair_id for d in demands),("E04","E05"))
        self.assertEqual(tuple(len(d.slots) for d in demands),(10,10))
        self.assertEqual(demands[0].slots,demands[1].slots)
        self.assertNotEqual(demands[0].scenario_sha256,demands[1].scenario_sha256)
        self.assertEqual(demands,inspect_family_parent_demands(replace(event,recipes=event.recipes[::-1])))
