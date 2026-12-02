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


def source_recipe_fixture():
    from mfx_research.p597_sim_coherent_event import SimParentWindow, SimParentBuildPlan, SimSourceRecipeEvent
    from mfx_research.p557_sim_event_windows import EventPivotPlan
    from mfx_research.p567_sim_event_adapters import SimEventRecipe
    from test_mfx_p527_sim_catalog_suite import _args_e04, _args_e05
    p = source(100)
    cutoff = T+timedelta(days=1)
    plan = SimParentBuildPlan((SimParentWindow(Timeframe.H1, cutoff-timedelta(hours=5), cutoff),
                               SimParentWindow(Timeframe.H4, cutoff-timedelta(hours=20), cutoff)))
    pivot = EventPivotPlan(cutoff, p.decision, 5, 5)
    return SimSourceRecipeEvent(p, plan, (SimEventRecipe("E04", "SIM:PIVOT", pivot, _args_e04()[1]),
                                       SimEventRecipe("E05", "SIM:RETEST", pivot, _args_e05()[1], (_args_e05()[3],))))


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


    def test_p600_parent_set_constructs_every_slot_without_resealing_per_parent(self):
        from unittest.mock import patch
        from mfx_research.p597_sim_coherent_event import (
            SimParentWindow, SimParentBuildPlan, build_sim_parents, seal_m15_event, derive_sim_parent_bar,
        )
        p = source()
        plan = SimParentBuildPlan((SimParentWindow(Timeframe.H1,T,p.decision),
                                   SimParentWindow(Timeframe.H4,T,p.decision)))
        with patch("mfx_research.p597_sim_coherent_event.seal_m15_event", wraps=seal_m15_event) as seal:
            rows = build_sim_parents(p,plan)
            self.assertEqual(seal.call_count,1)
        expected = tuple(derive_sim_parent_bar(p,w.target,w.start+i*timedelta(hours=1 if w.target is Timeframe.H1 else 4))
                         for w in plan.windows for i in range(w.count))
        self.assertEqual(rows,expected)
        with self.assertRaisesRegex(ValueError,"P598_COMPLETE"):
            build_sim_parents(p,SimParentBuildPlan((replace(plan.windows[0],end=p.decision+timedelta(hours=1)),)))


    def test_p601_coherent_event_is_source_and_plan_bound_and_preserves_quote(self):
        from mfx_research.p597_sim_coherent_event import SimParentWindow, SimParentBuildPlan, build_coherent_sim_event
        from mfx_research.p587_sim_event_aggregation import compare_m15_event_parent
        p=source()
        plan=SimParentBuildPlan((SimParentWindow(Timeframe.H1,T,p.decision),
                                 SimParentWindow(Timeframe.H4,T,p.decision)))
        a=build_coherent_sim_event(p,plan)
        self.assertEqual(a,build_coherent_sim_event(replace(p,bars=p.bars[::-1]),plan))
        self.assertEqual((a.packet.event_id,a.packet.decision,a.packet.quote),(p.event_id,p.decision,p.quote))
        self.assertEqual(len(a.packet.bars),21)
        self.assertEqual(compare_m15_event_parent(a.packet,Timeframe.H4,T,p.decision).status,"MATCH")
        self.assertFalse(a.native_source_admitted or a.release_ready)
        b=build_coherent_sim_event(p,SimParentBuildPlan(plan.windows[:1]))
        self.assertNotEqual(a.receipt_sha256,b.receipt_sha256)


    def test_p602_coherent_receipt_verification_rebuilds_prices_and_provenance(self):
        from mfx_research.p597_sim_coherent_event import (
            SimParentWindow, SimParentBuildPlan, build_coherent_sim_event, verify_coherent_sim_event,
        )
        p = source()
        plan = SimParentBuildPlan((SimParentWindow(Timeframe.H1, T, p.decision),))
        a = build_coherent_sim_event(p, plan)
        self.assertEqual(verify_coherent_sim_event(a, p, plan), a)
        parent = a.packet.bars[-1]
        altered = replace(parent, high=Decimal("1.130"))
        bad = replace(a, packet=replace(a.packet, bars=a.packet.bars[:-1]+(altered,)))
        for forged in (bad, replace(a, source_sha256="0"*64),
                       replace(a, native_source_admitted=True), replace(a, release_ready=True)):
            with self.assertRaisesRegex(ValueError, "P602_EXACT"):
                verify_coherent_sim_event(forged, p, plan)


    def test_p603_source_driven_detector_engine_runs_only_with_complete_derived_parents(self):
        from mfx_research.p597_sim_coherent_event import compute_source_derived_event, SimParentBuildPlan
        from mfx_research.unified_modes import MfxMode
        e = source_recipe_fixture()
        a = compute_source_derived_event(MfxMode.RESEARCH, e)
        b = compute_source_derived_event(MfxMode.VALIDATION, e)
        self.assertEqual(a, b)
        self.assertEqual((a.derived.coverage.required_count, a.derived.coverage.matched_count), (10, 10))
        self.assertFalse(a.release_ready or a.market_oos_verified)
        with self.assertRaises(ValueError):
            compute_source_derived_event(MfxMode.PRODUCTION, e)
        with self.assertRaises(ValueError):
            compute_source_derived_event(MfxMode.RESEARCH, replace(e, plan=SimParentBuildPlan(e.plan.windows[:1])))


    def test_p604_source_derived_verifier_binds_construction_detector_and_coverage(self):
        from mfx_research.p597_sim_coherent_event import compute_source_derived_event, verify_source_derived_event
        from mfx_research.unified_modes import MfxMode
        e = source_recipe_fixture()
        a = compute_source_derived_event(MfxMode.RESEARCH, e)
        self.assertEqual(verify_source_derived_event(a, e), a)
        for bad in (replace(a, built=replace(a.built, event_sha256="0"*64)),
                    replace(a, derived=replace(a.derived, receipt_sha256="1"*64)),
                    replace(a, market_oos_verified=True)):
            with self.assertRaisesRegex(ValueError, "P604_EXACT"):
                verify_source_derived_event(bad, e)
        changed = replace(e, source=replace(e.source, bars=(replace(e.source.bars[0], high=Decimal("1.130")),
                                                           *e.source.bars[1:])))
        with self.assertRaisesRegex(ValueError, "P604_EXACT"):
            verify_source_derived_event(a, changed)


    def test_p605_source_replay_preserves_exact_prefix_and_rejects_retroactive_price_revision(self):
        from mfx_research.p597_sim_coherent_event import replay_source_derived_events
        e = source_recipe_fixture()
        later = replace(e, source=replace(e.source, event_id="SIM:NEXT", decision=e.source.decision+timedelta(seconds=1)))
        a = replay_source_derived_events((e,))
        b = replay_source_derived_events((e,later))
        self.assertEqual(b.receipts[:1],a.receipts)
        self.assertEqual(b.prefix_sha256[:1],a.prefix_sha256)
        self.assertFalse(b.market_oos_verified or b.release_ready)
        changed = replace(later, source=replace(later.source, bars=(replace(later.source.bars[0], high=Decimal("1.130")),
                                                                  *later.source.bars[1:])))
        with self.assertRaisesRegex(ValueError,"P556_EVENT_HISTORY_REVISED"):
            replay_source_derived_events((e,changed))
        with self.assertRaises(ValueError):
            replay_source_derived_events((e,e))


    def test_p606_verified_append_matches_full_source_replay_and_rejects_forged_history(self):
        from mfx_research.p597_sim_coherent_event import replay_source_derived_events, append_source_derived_replay
        e = source_recipe_fixture()
        later = replace(e, source=replace(e.source, event_id="SIM:NEXT", decision=e.source.decision+timedelta(seconds=1)))
        a = replay_source_derived_events((e,))
        result = append_source_derived_replay(a,(e,),later)
        self.assertEqual(result,replay_source_derived_events((e,later)))
        for bad in (replace(a,prefix_sha256=("0"*64,)), replace(a,release_ready=True)):
            with self.assertRaisesRegex(ValueError,"P606_EXACT"):
                append_source_derived_replay(bad,(e,),later)
