"""Exact SIM-only cross-timeframe OHLC and recipe coverage tests."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal as D
import unittest

from forex_trading.market_data import Timeframe
from mfx_research.p547_sim_common_event import SimEventPacket
from mfx_research.p587_sim_event_aggregation import aggregate_m15_event_window
from test_mfx_p506_sim_exhaustion_protection import bar, T


def packet_fixture():
    start = T-timedelta(days=1)
    bars = tuple(bar(tf, start+span*i, "1.120", "1.100", "1.110")
                 for tf, span, count in ((Timeframe.M15, timedelta(minutes=15), 96),
                                         (Timeframe.H1, timedelta(hours=1), 24),
                                         (Timeframe.H4, timedelta(hours=4), 6),
                                         (Timeframe.D1, timedelta(days=1), 1))
                 for i in range(1, count+1))
    trigger = tuple(bar(Timeframe.M15, T+timedelta(minutes=15*i), "1.120", "1.100", "1.110")
                    for i in range(1, 5))
    return SimEventPacket("SIM:COHERENT", T+timedelta(hours=1), bars+trigger), start


def recipe_fixture():
    from mfx_research.p557_sim_event_windows import EventPivotPlan
    from mfx_research.p567_sim_event_adapters import SimEventRecipe
    from mfx_research.p577_derived_event_history import DerivedRecipeEvent
    from test_mfx_p527_sim_catalog_suite import _args_e04, _args_e05
    packet, _ = packet_fixture()
    plan = EventPivotPlan(T,T+timedelta(hours=1),5,5)
    return DerivedRecipeEvent(packet,(SimEventRecipe("E04","SIM:PIVOT",plan,_args_e04()[1]),
                                    SimEventRecipe("E05","SIM:RETEST",plan,_args_e05()[1],(_args_e05()[3],))))


class SimEventAggregationTests(unittest.TestCase):
    def test_p587_exact_m15_ohlc_fold_requires_all_closed_slots(self):
        packet, start = packet_fixture()
        rows = packet.bars
        changed = (replace(rows[0], open=D("1.105"), low=D("1.090")),
                   rows[1], replace(rows[2], high=D("1.130")), replace(rows[3], close=D("1.115")))
        altered = replace(packet, bars=changed+rows[4:])
        a = aggregate_m15_event_window(altered, Timeframe.H1, start, packet.decision)
        self.assertEqual((a.open,a.high,a.low,a.close,a.child_count),
                         (D("1.105"),D("1.130"),D("1.090"),D("1.115"),4))
        self.assertEqual(a.available_at, start+timedelta(hours=1))
        with self.assertRaisesRegex(ValueError, "P557_MISSING"):
            aggregate_m15_event_window(replace(packet,bars=rows[1:]),Timeframe.H1,start,packet.decision)
        with self.assertRaisesRegex(ValueError, "P557_GRID"):
            aggregate_m15_event_window(packet,Timeframe.H1,start+timedelta(minutes=15),packet.decision)


    def test_p588_parent_comparison_distinguishes_price_gap_and_causal_availability(self):
        from mfx_research.p587_sim_event_aggregation import compare_m15_event_parent
        packet, start = packet_fixture()
        def compare(p):
            return compare_m15_event_parent(p,Timeframe.H1,start,p.decision)
        self.assertEqual(compare(packet).status,"MATCH")
        parent = packet.bars[96]
        self.assertEqual(compare(replace(packet,bars=tuple(b for b in packet.bars if b!=parent))).status,"MISSING_PARENT")
        self.assertEqual(compare(replace(packet,bars=tuple(replace(b,high=D("1.130")) if b==parent else b for b in packet.bars))).status,"PRICE_MISMATCH")
        child = packet.bars[3]
        late = replace(child,observation=replace(child.observation,retrieved_at_utc=child.key.bar_end_utc+timedelta(seconds=1)))
        self.assertEqual(compare(replace(packet,bars=tuple(late if b==child else b for b in packet.bars))).status,"PARENT_PRECEDES_CHILD_AVAILABILITY")
        self.assertFalse(compare(packet).native_source_verified)


    def test_p589_higher_frame_folds_require_exact_complete_supported_edges(self):
        from mfx_research.p587_sim_event_aggregation import aggregate_event_window
        packet,start=packet_fixture()
        for child,target,count in ((Timeframe.H1,Timeframe.H4,4),
                                   (Timeframe.H1,Timeframe.D1,24),(Timeframe.H4,Timeframe.D1,6)):
            a=aggregate_event_window(packet,child,target,start,packet.decision)
            self.assertEqual((a.child,a.target,a.child_count,a.high),(child,target,count,D("1.120")))
        with self.assertRaisesRegex(ValueError,"P589_SUPPORTED"):
            aggregate_event_window(packet,Timeframe.H4,Timeframe.H1,start,packet.decision)
        with self.assertRaisesRegex(ValueError,"P557_MISSING"):
            aggregate_event_window(replace(packet,bars=packet.bars[:96]+packet.bars[97:]),Timeframe.H1,Timeframe.H4,start,packet.decision)


    def test_p590_hierarchical_parity_cannot_hide_intermediate_price_mismatch(self):
        from mfx_research.p587_sim_event_aggregation import compare_event_hierarchy
        packet,start=packet_fixture()
        for tf,count in ((Timeframe.H4,4),(Timeframe.D1,6)):
            result=compare_event_hierarchy(packet,tf,start,packet.decision)
            self.assertTrue(result.consistent)
            self.assertEqual(len(result.intermediate),count)
        h1=packet.bars[96]
        changed=replace(packet,bars=tuple(replace(b,close=D("1.115")) if b==h1 else b for b in packet.bars))
        result=compare_event_hierarchy(changed,Timeframe.H4,start,packet.decision)
        self.assertEqual(result.direct.status,"MATCH")
        self.assertFalse(result.consistent)
        self.assertEqual(result.intermediate[0].status,"PRICE_MISMATCH")


    def test_p591_window_audit_preserves_missing_child_and_parent_as_distinct_states(self):
        from mfx_research.p587_sim_event_aggregation import audit_m15_parent_window
        p,start=packet_fixture()
        self.assertEqual(audit_m15_parent_window(p,Timeframe.H1,start,p.decision).status,"MATCH")
        self.assertEqual(audit_m15_parent_window(replace(p,bars=p.bars[1:]),Timeframe.H1,start,p.decision).status,"MISSING_CHILD_SLOT")
        parent=p.bars[96]
        self.assertEqual(audit_m15_parent_window(replace(p,bars=tuple(b for b in p.bars if b!=parent)),Timeframe.H1,start,p.decision).status,"MISSING_PARENT")
        child=p.bars[3]
        late=replace(child,observation=replace(child.observation,retrieved_at_utc=child.key.bar_end_utc+timedelta(seconds=1)))
        changed=replace(p,bars=tuple(late if b==child else b for b in p.bars))
        self.assertEqual(audit_m15_parent_window(changed,Timeframe.H1,start,start+timedelta(hours=1)).status,"CHILD_NOT_KNOWN_AT_ASOF")
        with self.assertRaisesRegex(ValueError,"P557_GRID"):
            audit_m15_parent_window(p,Timeframe.H1,start+timedelta(minutes=15),p.decision)


    def test_p592_explicit_aggregation_plan_requires_every_parent_window(self):
        from mfx_research.p587_sim_event_aggregation import SimAggregationPlan, require_aggregation_plan, audit_aggregation_plan
        p,start=packet_fixture()
        plan=SimAggregationPlan((Timeframe.D1,Timeframe.H1,Timeframe.H4),start,T)
        self.assertEqual(len(require_aggregation_plan(p,plan,p.decision)),31)
        changed=replace(p,bars=p.bars[1:])
        audit=audit_aggregation_plan(changed,plan,p.decision)
        self.assertEqual(sum(r.status=="MISSING_CHILD_SLOT" for r in audit),3)
        with self.assertRaisesRegex(ValueError,"P592_AGGREGATION"):
            require_aggregation_plan(changed,plan,p.decision)
        with self.assertRaisesRegex(ValueError,"P592_EXACT"):
            replace(plan,targets=(Timeframe.H4,Timeframe.H1))


    def test_p593_recipe_coverage_witnesses_exactly_consumed_distinct_parent_bars(self):
        from mfx_research.p587_sim_event_aggregation import audit_recipe_aggregation
        e=recipe_fixture()
        a=audit_recipe_aggregation(e)
        self.assertEqual((a.required_count,a.matched_count),(10,10))
        self.assertEqual(len({(w.target,w.start) for w in a.windows}),10)
        missing=replace(e,packet=replace(e.packet,bars=e.packet.bars[:16]+e.packet.bars[17:]))
        b=audit_recipe_aggregation(missing)
        self.assertEqual((b.required_count,b.matched_count),(10,9))
        self.assertIn("MISSING_CHILD_SLOT",tuple(w.status for w in b.windows))


    def test_p594_strict_derived_engine_requires_complete_coherent_higher_frame_coverage(self):
        from mfx_research.p587_sim_event_aggregation import compute_aggregate_checked_derived_event
        from mfx_research.unified_modes import MfxMode
        e=recipe_fixture()
        a=compute_aggregate_checked_derived_event(MfxMode.RESEARCH,e)
        self.assertEqual(a,compute_aggregate_checked_derived_event(MfxMode.VALIDATION,e))
        self.assertFalse(a.market_oos_verified or a.release_ready)
        rows=e.packet.bars
        bad=replace(e,packet=replace(e.packet,bars=rows[:119]+(replace(rows[119],high=D("1.130")),)+rows[120:]))
        with self.assertRaisesRegex(ValueError,"P594_RECIPE"):
            compute_aggregate_checked_derived_event(MfxMode.RESEARCH,bad)
        with self.assertRaises(ValueError):
            compute_aggregate_checked_derived_event(MfxMode.PRODUCTION,e)


    def test_p595_exact_aggregate_checked_receipt_rebuild_rejects_forged_coverage(self):
        from mfx_research.p587_sim_event_aggregation import compute_aggregate_checked_derived_event, verify_aggregate_checked_derived_event
        from mfx_research.unified_modes import MfxMode
        e=recipe_fixture()
        a=compute_aggregate_checked_derived_event(MfxMode.RESEARCH,e)
        self.assertEqual(verify_aggregate_checked_derived_event(a,e),a)
        for bad in (replace(a,receipt_sha256="0"*64),replace(a,release_ready=True),
                    replace(a,coverage=replace(a.coverage,native_source_verified=True)),
                    replace(a,coverage=replace(a.coverage,matched_count=0))):
            with self.assertRaisesRegex(ValueError,"P595_EXACT"):
                verify_aggregate_checked_derived_event(bad,e)


    def test_p596_aggregate_checked_replay_binds_complete_parent_witnesses_to_causal_prefix(self):
        from mfx_research.p587_sim_event_aggregation import replay_aggregate_checked_events
        e=recipe_fixture()
        later=replace(e,packet=replace(e.packet,event_id="SIM:COHERENT-2",decision=e.packet.decision+timedelta(seconds=1)))
        a=replay_aggregate_checked_events((e,))
        b=replay_aggregate_checked_events((e,later))
        self.assertEqual(b.receipts[:1],a.receipts)
        self.assertEqual(b.prefix_sha256[:1],a.prefix_sha256)
        self.assertFalse(b.market_oos_verified or b.release_ready)
        with self.assertRaisesRegex(ValueError,"P556_EVENT_ID_REUSED"):
            replay_aggregate_checked_events((e,replace(later,packet=replace(later.packet,event_id=e.packet.event_id))))
        missing=replace(later,packet=replace(later.packet,bars=later.packet.bars[:16]+later.packet.bars[17:]))
        with self.assertRaisesRegex(ValueError,"P594_RECIPE"):
            replay_aggregate_checked_events((e,missing))
