"""Recipe-driven exact coherent parent planning and replay regressions."""
from dataclasses import replace
from datetime import timedelta
import unittest

from forex_trading.market_data import Timeframe
from mfx_research.p617_sim_auto_parent_plan import plan_all_complete_parents
from test_mfx_p597_sim_coherent_event import source, source_recipe_fixture, T


def full_catalog_fixture():
    from decimal import Decimal as D
    from forex_trading.quotes import Quote, QuoteQuality
    from mfx_research.p557_sim_event_windows import EventPivotPlan, EventTriggerPlan
    from mfx_research.p567_sim_event_adapters import EventPullbackPlan, EventFalseBreakPlan, EventCostTerms, SimEventRecipe
    from test_mfx_p527_sim_catalog_suite import _all_scenarios
    original={s.pair_id:s.args for s in _all_scenarios()}
    pull,history,_,_=original["E02"]
    days=max(len(pull.daily),original["E01"][1].context_count,original["E07"][1].daily_count,
             original["P01"][1].structure.context_count,original["P03"][1].context_count)
    p=source(days*96+4)
    cutoff=T+timedelta(days=days)
    end=p.decision
    # Retain a known synthetic pretrigger micro-pivot fixture, never external prices.
    rows=list(p.bars)
    for i,b in enumerate(history,days*96-len(history)):
        rows[i]=replace(rows[i],open=b.open,high=b.high,low=b.low,close=b.close)
    p=replace(p,bars=tuple(rows),quote=Quote("SIM:OFFLINE","SIM:REV1",end,end,D("1.110"),D("1.1102"),QuoteQuality.VERIFIED))
    trigger=EventTriggerPlan(cutoff,cutoff+timedelta(minutes=30),cutoff,cutoff,cutoff)
    recipes=[]
    for pair,args in sorted(original.items()):
        data,policy=args[:2]
        terms=args[3:]
        if pair=="E02":
            plan=EventPullbackPlan(cutoff,len(pull.daily),len(pull.four_hour),len(history))
            policy,terms=None,()
        elif pair=="E03":
            plan=cutoff
        elif pair=="E04":
            plan=EventPivotPlan(cutoff,trigger.trigger_end,len(data.four_hour),len(data.hourly))
        elif pair=="E05":
            plan=EventPivotPlan(cutoff,trigger.trigger_end,len(data.h4),len(data.h1))
        elif pair=="E08":
            pivot=EventPivotPlan(cutoff,trigger.trigger_end,len(data.breakout.h4),len(data.breakout.h1))
            plan=EventFalseBreakPlan(pivot,trigger,0)
        elif pair=="P02":
            plan=EventPivotPlan(cutoff,trigger.trigger_end,len(data.h4),len(data.h1))
        else:
            plan=trigger
        if pair in ("E01","E06","E07","E08"):
            terms=(*args[3:-2],*(EventCostTerms(c.exits,c.costs) for c in args[-2:]))
        elif pair in ("P01","P02","P03"):
            terms=args[3:-1]
        recipes.append(SimEventRecipe(pair,"SIM:COMMON-"+pair,plan,policy,terms))
    return p,tuple(recipes)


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


    def test_p623_full_catalog_executes_all_eleven_families_on_one_coherent_source_event(self):
        from mfx_research.p617_sim_auto_parent_plan import compute_full_catalog_automatic_event
        from mfx_research.unified_modes import MfxMode
        p,recipes=full_catalog_fixture()
        with self.assertRaisesRegex(ValueError,"P580_MISSING"):
            compute_full_catalog_automatic_event(MfxMode.RESEARCH,p,recipes[:-1])
        a=compute_full_catalog_automatic_event(MfxMode.RESEARCH,p,recipes)
        candidate=a.computed.derived.evidence.candidate
        self.assertEqual(len(candidate.suite.families),11)
        self.assertEqual(len(candidate.projection.labels),22)
        self.assertEqual(len({r.label for r in candidate.projection.labels}),22)
        self.assertEqual(candidate.projection.unevaluated_pairs,())
        self.assertFalse(candidate.source_numeric_approved or candidate.release_ready or a.market_oos_verified)


    def test_p624_auto_rebuild_rejects_forged_demands_and_reference_only_coverage(self):
        from mfx_research.p617_sim_auto_parent_plan import (
            compute_automatic_source_event,verify_automatic_source_event,
            compute_automatic_six_frame_event,verify_automatic_six_frame_event,
        )
        from mfx_research.unified_modes import MfxMode
        from test_mfx_p607_sim_m5_source import six_frame_fixture
        e=source_recipe_fixture()
        a=compute_automatic_source_event(MfxMode.RESEARCH,e.source,e.recipes)
        self.assertEqual(a,verify_automatic_source_event(a,e.source,e.recipes))
        with self.assertRaisesRegex(ValueError,"P624_EXACT"):
            verify_automatic_source_event(replace(a,plan_audit=replace(a.plan_audit,required_count=1)),e.source,e.recipes)
        f=six_frame_fixture()
        b=compute_automatic_six_frame_event(MfxMode.RESEARCH,f.source,f.projection,f.recipes)
        self.assertEqual(b,verify_automatic_six_frame_event(b,f.source,f.projection,f.recipes))
        with self.assertRaisesRegex(ValueError,"P624_EXACT"):
            verify_automatic_six_frame_event(replace(b,reference_only_slots=()),f.source,f.projection,f.recipes)


    def test_p625_automatic_replay_freezes_family_profile_and_policy_while_recompiling_parent_windows(self):
        from mfx_research.p617_sim_auto_parent_plan import SimAutomaticSourceEvent,replay_automatic_source_events
        from mfx_research.p577_derived_event_history import DerivedCoverageProfile
        e=source_recipe_fixture()
        a=SimAutomaticSourceEvent(e.source,e.recipes)
        b=replace(a,source=replace(a.source,event_id="SIM:NEXT",decision=a.source.decision+timedelta(seconds=1)))
        profile=DerivedCoverageProfile(("E04","E05"))
        first=replay_automatic_source_events((a,),profile)
        extended=replay_automatic_source_events((a,b),profile)
        self.assertEqual(extended.receipts[:1],first.receipts)
        self.assertEqual(extended.prefix_sha256[:1],first.prefix_sha256)
        changed=replace(b.recipes[0],plan=replace(b.recipes[0].plan,h1_count=6))
        with self.assertRaisesRegex(ValueError,"P625_AUTO_REPLAY_POLICY"):
            replay_automatic_source_events((a,replace(b,recipes=(changed,b.recipes[1]))),profile)


    def test_p626_verified_automatic_append_preserves_profile_policy_and_exact_parent_plan_history(self):
        from mfx_research.p617_sim_auto_parent_plan import (
            SimAutomaticSourceEvent,replay_automatic_source_events,append_automatic_source_replay,
        )
        from mfx_research.p577_derived_event_history import DerivedCoverageProfile
        e=source_recipe_fixture()
        a=SimAutomaticSourceEvent(e.source,e.recipes)
        b=replace(a,source=replace(a.source,event_id="SIM:NEXT",decision=a.source.decision+timedelta(seconds=1)))
        profile=DerivedCoverageProfile(("E04","E05"))
        first=replay_automatic_source_events((a,),profile)
        result=append_automatic_source_replay(first,(a,),b,profile)
        self.assertEqual(result,replay_automatic_source_events((a,b),profile))
        with self.assertRaisesRegex(ValueError,"P626_EXACT"):
            append_automatic_source_replay(replace(first,policy_sha256="0"*64),(a,),b,profile)
