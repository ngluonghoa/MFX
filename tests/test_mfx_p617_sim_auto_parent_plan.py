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


    def test_p619_minimal_parent_plan_binds_actual_demands_and_accounts_for_unused_gap_slots(self):
        from mfx_research.p617_sim_auto_parent_plan import audit_automatic_parent_plan
        e=source_recipe_fixture()
        a=audit_automatic_parent_plan(e.source,e.recipes)
        self.assertEqual(a.minimal,e.plan)
        self.assertEqual((a.required_count,a.materialized_count,a.unconsumed_count),(10,10,0))
        self.assertEqual(a,audit_automatic_parent_plan(e.source,e.recipes[::-1]))
        # Separate historical lookbacks require an explicit contiguous envelope.
        shifted=replace(e.recipes[0],plan=replace(e.recipes[0].plan,
                        cutoff=e.recipes[0].plan.cutoff-timedelta(hours=4),
                        trigger_end=e.recipes[0].plan.trigger_end-timedelta(hours=4)))
        b=audit_automatic_parent_plan(e.source,(shifted,e.recipes[1]))
        self.assertGreater(b.required_count,a.required_count)
        self.assertEqual(b.materialized_count,b.required_count+b.unconsumed_count)


    def test_p620_compiled_minimal_source_event_preserves_exact_detector_input_digests(self):
        from mfx_research.p617_sim_auto_parent_plan import compile_automatic_source_event
        from mfx_research.p597_sim_coherent_event import compute_source_derived_event
        from mfx_research.unified_modes import MfxMode
        e=source_recipe_fixture()
        audit,compiled=compile_automatic_source_event(e.source,e.recipes)
        self.assertEqual(compiled,e)
        self.assertEqual(compute_source_derived_event(MfxMode.RESEARCH,compiled),
                         compute_source_derived_event(MfxMode.RESEARCH,e))
        self.assertEqual(audit.required_count,10)
        broken=replace(e.source,bars=e.source.bars[16:])
        with self.assertRaises(ValueError):
            compile_automatic_source_event(broken,e.recipes)


    def test_p621_automatic_source_receipt_binds_plan_and_real_detector_receipt_across_modes(self):
        from mfx_research.p617_sim_auto_parent_plan import compute_automatic_source_event
        from mfx_research.unified_modes import MfxMode
        e=source_recipe_fixture()
        a=compute_automatic_source_event(MfxMode.RESEARCH,e.source,e.recipes)
        self.assertEqual(a,compute_automatic_source_event(MfxMode.VALIDATION,e.source,e.recipes[::-1]))
        self.assertEqual(a.plan_audit.required_count,a.computed.derived.coverage.required_count)
        self.assertFalse(a.market_oos_verified or a.release_ready)
        with self.assertRaises(ValueError):
            compute_automatic_source_event(MfxMode.PRODUCTION,e.source,e.recipes)


    def test_p622_automatic_six_frame_plan_marks_unconsumed_reference_only_daily_slot(self):
        from mfx_research.p617_sim_auto_parent_plan import compute_automatic_six_frame_event
        from mfx_research.unified_modes import MfxMode
        from test_mfx_p607_sim_m5_source import six_frame_fixture
        e=six_frame_fixture()
        a=compute_automatic_six_frame_event(MfxMode.RESEARCH,e.source,e.projection,e.recipes)
        self.assertEqual(a.reference_only_slots,((Timeframe.D1,T),))
        self.assertEqual(a.plan_audit.required_count,10)
        self.assertEqual(a.computed.computed.built.plan,e.parents)
        self.assertFalse(a.computed.early_entry_authorized or a.release_ready)
