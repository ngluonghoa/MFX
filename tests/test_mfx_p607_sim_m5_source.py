"""Offline reference-only M5 source and six-frame projection regressions."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
import unittest

from forex_trading.market_data import Timeframe, BarCoverage
from mfx_research.p607_sim_m5_source import SimM5Source, seal_sim_m5_source
from test_mfx_p506_sim_exhaustion_protection import bar, T


def m5_source(count=12):
    rows = []
    for i in range(count):
        end = T+timedelta(minutes=5*(i+1))
        original = bar(Timeframe.M15, end, "1.120", "1.100", "1.110")
        key = replace(original.key, timeframe=Timeframe.M5, bar_start_utc=end-timedelta(minutes=5))
        rows.append(replace(original, key=key, observation=replace(original.observation, stream_id="SIM:M5")))
    return SimM5Source("SIM:M5-SOURCE", rows[-1].key.bar_end_utc, tuple(rows))


def six_frame_fixture():
    from mfx_research.p607_sim_m5_source import SimM5ProjectionPlan, SimSixFrameRecipeEvent
    from mfx_research.p597_sim_coherent_event import SimParentBuildPlan, SimParentWindow
    from test_mfx_p597_sim_coherent_event import source_recipe_fixture
    p=m5_source(300)
    e=source_recipe_fixture()
    plan=SimParentBuildPlan((SimParentWindow(Timeframe.D1,T,T+timedelta(days=1)),*e.plan.windows))
    return SimSixFrameRecipeEvent(p,SimM5ProjectionPlan(T,p.decision),plan,e.recipes)


class SimM5SourceTests(unittest.TestCase):
    def test_p607_seal_exact_contiguous_m5_reference_without_enabling_early_entry(self):
        p = m5_source()
        a = seal_sim_m5_source(p)
        self.assertEqual(a, seal_sim_m5_source(replace(p, bars=p.bars[::-1])))
        self.assertFalse(a.early_entry_authorized)
        for rows in (p.bars[1:2]+p.bars[3:], p.bars+(p.bars[0],),
                     (replace(p.bars[0], coverage=BarCoverage.PARTIAL),)+p.bars[1:],
                     (replace(p.bars[0], observation=replace(p.bars[0].observation,
                         license_scope_claim="UNKNOWN")),)+p.bars[1:]):
            with self.assertRaises(ValueError):
                seal_sim_m5_source(replace(p, bars=rows))
        with self.assertRaisesRegex(ValueError,"P607_FUTURE"):
            seal_sim_m5_source(replace(p,decision=p.decision-timedelta(seconds=1)))


    def test_p608_reference_window_rejects_future_retrieval_and_incomplete_slots(self):
        from mfx_research.p607_sim_m5_source import select_m5_reference_window
        p = m5_source()
        end = T+timedelta(minutes=15)
        self.assertEqual(select_m5_reference_window(p,T,end,end),p.bars[:3])
        late = replace(p.bars[2],observation=replace(p.bars[2].observation,retrieved_at_utc=end+timedelta(seconds=1)))
        changed = replace(p,bars=p.bars[:2]+(late,)+p.bars[3:])
        with self.assertRaisesRegex(ValueError,"P608_REFERENCE_NOT_KNOWN"):
            select_m5_reference_window(changed,T,end,end)
        with self.assertRaisesRegex(ValueError,"P608_COMPLETE"):
            select_m5_reference_window(p,T-timedelta(minutes=5),end,end)
        with self.assertRaises(ValueError):
            select_m5_reference_window(p,T,end,T)


    def test_p609_m5_materialized_m15_and_m30_use_exact_child_prices_and_availability(self):
        from mfx_research.p607_sim_m5_source import derive_m5_reference_parent
        from mfx_research.p587_sim_event_aggregation import _fold_rows
        p = m5_source()
        rows = (replace(p.bars[0],open=D("1.105"),low=D("1.090")),p.bars[1],
                replace(p.bars[2],high=D("1.130"),close=D("1.115")))+p.bars[3:]
        p = replace(p,bars=rows)
        for tf,count in ((Timeframe.M15,3),(Timeframe.M30,6)):
            parent = derive_m5_reference_parent(p,tf,T,p.decision)
            w = _fold_rows(rows[:count],tf)
            self.assertEqual((parent.open,parent.high,parent.low,parent.close),(w.open,w.high,w.low,w.close))
            self.assertEqual(parent.observation.raw_sha256,w.child_sha256)
            self.assertEqual(parent.first_known_utc,w.available_at)
        with self.assertRaisesRegex(ValueError,"P609_SUPPORTED"):
            derive_m5_reference_parent(p,Timeframe.H1,T,p.decision)


    def test_p610_exact_projection_plan_uses_all_m5_source_without_silent_truncation(self):
        from mfx_research.p607_sim_m5_source import SimM5ProjectionPlan, project_m5_to_m15
        from mfx_research.p597_sim_coherent_event import seal_m15_event
        p=m5_source()
        plan=SimM5ProjectionPlan(T,p.decision)
        a=project_m5_to_m15(p,plan)
        self.assertEqual(len(a.bars),4)
        self.assertEqual(seal_m15_event(a).event_id,p.event_id)
        self.assertEqual(a,project_m5_to_m15(replace(p,bars=p.bars[::-1]),plan))
        with self.assertRaisesRegex(ValueError,"P610_EXACT"):
            project_m5_to_m15(p,replace(plan,end=T+timedelta(minutes=30)))
        with self.assertRaises(ValueError):
            SimM5ProjectionPlan(T+timedelta(minutes=15),p.decision)


    def test_p611_m30_direct_and_m15_hierarchy_agree_prices_and_child_availability(self):
        from mfx_research.p607_sim_m5_source import compare_m5_m30_hierarchy, _crosscheck_m30, derive_m5_reference_parent
        p=m5_source()
        row=p.bars[5]
        late=replace(row,observation=replace(row.observation,retrieved_at_utc=row.first_known_utc+timedelta(seconds=1)))
        p=replace(p,bars=p.bars[:5]+(late,)+p.bars[6:])
        a=compare_m5_m30_hierarchy(p,T)
        self.assertTrue(a.matched)
        self.assertEqual(a.direct.first_known_utc,late.observation.retrieved_at_utc)
        rows=tuple(derive_m5_reference_parent(p,Timeframe.M15,T+timedelta(minutes=15*i),p.decision) for i in range(2))
        self.assertFalse(_crosscheck_m30(replace(a.direct,high=D("1.130")),rows).matched)
        with self.assertRaises(ValueError):
            compare_m5_m30_hierarchy(p,T+timedelta(hours=1))


    def test_p612_projection_binds_all_m15_and_m30_windows_to_one_m5_source(self):
        from mfx_research.p607_sim_m5_source import SimM5ProjectionPlan, project_m5_reference
        p=m5_source()
        plan=SimM5ProjectionPlan(T,p.decision)
        a=project_m5_reference(p,plan)
        self.assertEqual((len(a.m15.bars),len(a.m30)),(4,2))
        self.assertTrue(all(c.matched for c in a.m30))
        self.assertFalse(a.early_entry_authorized or a.native_source_admitted)
        self.assertEqual(a,project_m5_reference(replace(p,bars=p.bars[::-1]),plan))
        changed=replace(p,bars=(replace(p.bars[0],low=D("1.090")),)+p.bars[1:])
        self.assertNotEqual(a.receipt_sha256,project_m5_reference(changed,plan).receipt_sha256)


    def test_p613_six_frame_reference_pipeline_feeds_actual_derived_detector_engine(self):
        from mfx_research.p607_sim_m5_source import compute_six_frame_event
        from mfx_research.p597_sim_coherent_event import SimParentBuildPlan
        from mfx_research.unified_modes import MfxMode
        e=six_frame_fixture()
        a=compute_six_frame_event(MfxMode.RESEARCH,e)
        self.assertEqual(a,compute_six_frame_event(MfxMode.VALIDATION,e))
        self.assertEqual((len(a.projection.m15.bars),len(a.projection.m30)),(100,50))
        self.assertEqual({b.key.timeframe for b in a.computed.built.packet.bars},
                         {Timeframe.M15,Timeframe.H1,Timeframe.H4,Timeframe.D1})
        self.assertFalse(a.early_entry_authorized or a.market_oos_verified or a.release_ready)
        with self.assertRaisesRegex(ValueError,"P613_ALL"):
            compute_six_frame_event(MfxMode.RESEARCH,replace(e,parents=SimParentBuildPlan(e.parents.windows[1:])))
        with self.assertRaises(ValueError):
            compute_six_frame_event(MfxMode.PRODUCTION,e)


    def test_p614_exact_six_frame_rebuild_rejects_forged_m5_m30_and_authority(self):
        from mfx_research.p607_sim_m5_source import compute_six_frame_event, verify_six_frame_event
        from mfx_research.unified_modes import MfxMode
        e=six_frame_fixture()
        a=compute_six_frame_event(MfxMode.RESEARCH,e)
        self.assertEqual(verify_six_frame_event(a,e),a)
        m30=a.projection.m30
        for bad in (replace(a,projection=replace(a.projection,m30=(replace(m30[0],matched=False),*m30[1:]))),
                    replace(a,early_entry_authorized=True),replace(a,market_oos_verified=True),
                    replace(a,projection=replace(a.projection,source_sha256="0"*64))):
            with self.assertRaisesRegex(ValueError,"P614_EXACT"):
                verify_six_frame_event(bad,e)


    def test_p615_six_frame_replay_rejects_hidden_m5_revision_even_if_parent_ohlc_unchanged(self):
        from mfx_research.p607_sim_m5_source import replay_six_frame_events
        e=six_frame_fixture()
        later=replace(e,source=replace(e.source,event_id="SIM:M5-NEXT",decision=e.source.decision+timedelta(seconds=1)))
        a=replay_six_frame_events((e,))
        b=replay_six_frame_events((e,later))
        self.assertEqual(b.receipts[:1],a.receipts)
        self.assertEqual(b.prefix_sha256[:1],a.prefix_sha256)
        row=later.source.bars[1]
        changed=replace(row,close=D("1.115"))
        bad=replace(later,source=replace(later.source,bars=(later.source.bars[0],changed,*later.source.bars[2:])))
        with self.assertRaisesRegex(ValueError,"P615_M5_REFERENCE_REVISED"):
            replay_six_frame_events((e,bad))


    def test_p616_six_frame_append_verifies_exact_previous_source_and_candidate_prefix(self):
        from mfx_research.p607_sim_m5_source import replay_six_frame_events, append_six_frame_replay
        e=six_frame_fixture()
        later=replace(e,source=replace(e.source,event_id="SIM:M5-NEXT",decision=e.source.decision+timedelta(seconds=1)))
        a=replay_six_frame_events((e,))
        self.assertEqual(append_six_frame_replay(a,(e,),later),replay_six_frame_events((e,later)))
        for bad in (replace(a,prefix_sha256=("0"*64,)),replace(a,release_ready=True)):
            with self.assertRaisesRegex(ValueError,"P616_EXACT"):
                append_six_frame_replay(bad,(e,),later)
