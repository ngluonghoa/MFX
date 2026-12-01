"""Hermetic E08 structural false-break evidence."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest

from forex_trading.market_data import (
    BarCoverage, BarLifecycle, BarSide, MarketBar, MarketBarKey,
    Observation, SourceQuality, Timeframe,
)
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p416_sim_break_retest_research import BreakRetestBars, BreakRetestPolicy
from mfx_research.p456_sim_false_break_research import FalseBreakBars, validate_false_break_inputs

D = Decimal
T = datetime(2026, 11, 10, 8, tzinfo=timezone.utc)


def bar(tf, end, hi, lo, close):
    span = {Timeframe.H4: timedelta(hours=4), Timeframe.H1: timedelta(hours=1),
            Timeframe.M15: timedelta(minutes=15)}[tf]
    key = MarketBarKey("SIM:EURUSD",tf,end-span,end,"SIM:UTC-CLOSED","SIM:AGG",BarSide.MID)
    obs = Observation("SIM:OFFLINE","SIM:"+tf.value,"SIM:IN_MEMORY","SIM:REV1",
                      "e"*64,end,end,"SIM:UTC","SYNTHETIC_ONLY")
    return MarketBar(key,obs,1,end,D(close),D(hi),D(lo),D(close),
                     BarLifecycle.CLOSED,BarCoverage.COMPLETE,SourceQuality.VERIFIED)


def fixture():
    context=(("1.105","1.090","1.100"),("1.120","1.100","1.110"),
             ("1.110","1.095","1.105"),("1.115","1.100","1.110"),
             ("1.135","1.115","1.130"))
    h4=tuple(bar(Timeframe.H4,T-timedelta(hours=4*(len(context)-1-i)),*v)
             for i,v in enumerate(context))
    h1=tuple(bar(Timeframe.H1,T-timedelta(hours=len(context)-1-i),*v)
             for i,v in enumerate(context))
    values=(("1.132","1.119","1.121"),("1.125","1.114","1.116"),
            ("1.120","1.108","1.110"))
    m15=tuple(bar(Timeframe.M15,T+timedelta(minutes=15*(i+1)),*v)
              for i,v in enumerate(values))
    c1=tuple(bar(Timeframe.H1,T+timedelta(hours=i),"1.125","1.100","1.110")
             for i in (1,2))
    c4=tuple(bar(Timeframe.H4,T+timedelta(hours=4*i),"1.125","1.095","1.105")
             for i in (1,2))
    p=BreakRetestPolicy("SIM:E08",SyntheticPivotParameters("SIM:PIVOT",1,1),
                        2,12,D("0.25"),D("1.5"))
    return FalseBreakBars(BreakRetestBars(h4,h1,m15),c1,c4),p,T+timedelta(hours=8)


class FalseBreakResearchTests(unittest.TestCase):
    def test_p456_closed_false_break_windows_and_confirm_lineage(self):
        data,p,decision=fixture()
        self.assertEqual(validate_false_break_inputs(data,p,decision),T)
        self.assertEqual(validate_false_break_inputs(replace(data,confirm_h1=(),confirm_h4=()),
                         p,T+timedelta(minutes=45)),T)
        with self.assertRaises(ValueError):
            validate_false_break_inputs(data,p,T+timedelta(hours=1))
        changed=tuple(replace(b,observation=replace(b.observation,stream_id="SIM:OTHER"))
                      for b in data.confirm_h4)
        with self.assertRaisesRegex(ValueError,"LINEAGE"):
            validate_false_break_inputs(replace(data,confirm_h4=changed),p,decision)
        with self.assertRaisesRegex(ValueError,"BOUNDED"):
            validate_false_break_inputs(replace(data,confirm_h1=list(data.confirm_h1)),p,decision)

    def test_p457_preknown_opposite_breakout_and_bilateral_reclaim_level(self):
        from mfx_research.p456_sim_false_break_research import observe_false_break_context
        data,p,decision=fixture()
        ctx=observe_false_break_context("S6",data,p,decision)
        self.assertEqual((ctx.level,ctx.known_at),(D("1.120"),T))
        self.assertNotEqual(ctx.breakout.h4.event_id,ctx.breakout.h1.event_id)
        self.assertIsNone(observe_false_break_context("FX-B9",data,p,decision))
        weak=replace(data.breakout.h1[-1],close=D("1.120"))
        bad=replace(data,breakout=replace(data.breakout,h1=data.breakout.h1[:-1]+(weak,)))
        self.assertIsNone(observe_false_break_context("S6",bad,p,decision))
        with self.assertRaisesRegex(ValueError,"ONLY_E08"):
            observe_false_break_context("B5",data,p,decision)

    def test_p458_fxb9_needs_positive_outside_range_witness_not_absence(self):
        from mfx_research.p456_sim_false_break_research import FalseBreakScopePolicy, observe_false_break_scope
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        s=observe_false_break_scope("S6",data,p,decision,scope)
        self.assertEqual((s.kind,s.lower,s.upper),("S6_PREBREAK_RANGE_HYPOTHESIS",D("1.090"),D("1.120")))
        k=D("2.300")
        def mirror(b):
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        rb=BreakRetestBars(*(tuple(mirror(b) for b in rows) for rows in
                             (data.breakout.h4,data.breakout.h1,data.breakout.retest)))
        rd=replace(data,breakout=rb,confirm_h1=tuple(map(mirror,data.confirm_h1)),
                   confirm_h4=tuple(map(mirror,data.confirm_h4)))
        self.assertIsNone(observe_false_break_scope("FX-B9",rd,p,decision,scope))
        start=rb.h1[0].key.bar_start_utc
        seed=tuple(bar(Timeframe.H1,start-timedelta(hours=i),"1.220","1.200","1.210")
                   for i in (3,2,1,0))
        s=observe_false_break_scope("FX-B9",replace(rd,range_seed=seed),p,decision,scope)
        self.assertEqual(s.kind,"FXB9_OUTSIDE_VALIDATED_PRIOR_RANGE")
        inside=tuple(replace(b,open=D("1.180"),close=D("1.180"),low=D("1.170"),high=D("1.190"))
                     for b in seed)
        self.assertIsNone(observe_false_break_scope("FX-B9",replace(rd,range_seed=inside),p,decision,scope))

    def test_p459_first_failed_pivot_watch_is_pre_reclaim_and_bounded(self):
        from mfx_research.p456_sim_false_break_research import FalseBreakScopePolicy, observe_false_break_watch
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        w=observe_false_break_watch("S6",data,p,decision,scope)
        self.assertEqual((w.index,w.level,w.invalidation,w.known_at),
                         (0,D("1.120"),D("1.13875"),T+timedelta(minutes=15)))
        for changed in (replace(data.breakout.retest[0],high=D("1.150")),
                        replace(data.breakout.retest[0],close=D("1.119"))):
            bad=replace(data,breakout=replace(data.breakout,retest=(changed,)+data.breakout.retest[1:]))
            self.assertIsNone(observe_false_break_watch("S6",bad,p,decision,scope))

    def test_p460_causal_closed_reclaim_and_s6_original_range_hypothesis(self):
        from mfx_research.p456_sim_false_break_research import FalseBreakScopePolicy, observe_false_break_early
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        e=observe_false_break_early("S6",data,p,decision,scope)
        self.assertEqual((e.index,e.close,e.micro_level,e.known_at),
                         (1,D("1.116"),D("1.114"),T+timedelta(minutes=30)))
        old=data.breakout.retest[0]
        late=replace(old,observation=replace(old.observation,retrieved_at_utc=T+timedelta(minutes=16)))
        bad=replace(data,breakout=replace(data.breakout,retest=(late,)+data.breakout.retest[1:]))
        self.assertIsNone(observe_false_break_early("S6",bad,p,decision,scope))
        gap=replace(data.breakout.retest[1],low=D("1.080"),open=D("1.085"),close=D("1.085"))
        bad=replace(data,breakout=replace(data.breakout,retest=(old,gap)+data.breakout.retest[2:]))
        self.assertIsNone(observe_false_break_early("S6",bad,p,decision,scope))

    def test_p461_later_micro_cross_no_chase_and_no_reclaimed_pivot_loss(self):
        from mfx_research.p456_sim_false_break_research import FalseBreakScopePolicy, observe_false_break_micro
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        v=observe_false_break_micro("S6",data,p,decision,scope)
        self.assertEqual((v.index,v.close,v.distance,v.known_at),
                         (2,D("1.110"),D("0.010"),T+timedelta(minutes=45)))
        self.assertIsNone(observe_false_break_micro("S6",data,replace(p,chase_tr_multiple=D("0.5")),
                          decision,scope))
        b=replace(data.breakout.retest[-1],high=D("1.125"),open=D("1.121"),close=D("1.121"))
        bad=replace(data,breakout=replace(data.breakout,retest=data.breakout.retest[:-1]+(b,)))
        self.assertIsNone(observe_false_break_micro("S6",bad,p,decision,scope))

    def test_p462_s6_h1_confirmation_not_forced_to_fxb9_h4_requirement(self):
        from mfx_research.p456_sim_false_break_research import FalseBreakScopePolicy, observe_false_break_confirmation
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        c=observe_false_break_confirmation("S6",replace(data,confirm_h4=()),p,decision,scope)
        self.assertEqual((c.h1_index,c.h4_index,c.known_at),(1,None,T+timedelta(hours=2)))
        self.assertIsNone(observe_false_break_confirmation("S6",replace(data,confirm_h1=data.confirm_h1[:1]),
                          p,decision,scope))
        k=D("2.300")
        def mirror(b):
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        rb=BreakRetestBars(*(tuple(mirror(b) for b in rows) for rows in
                             (data.breakout.h4,data.breakout.h1,data.breakout.retest)))
        start=rb.h1[0].key.bar_start_utc
        seed=tuple(bar(Timeframe.H1,start-timedelta(hours=i),"1.220","1.200","1.210") for i in (3,2,1,0))
        rd=replace(data,breakout=rb,confirm_h1=tuple(map(mirror,data.confirm_h1)),
                   confirm_h4=tuple(map(mirror,data.confirm_h4)),range_seed=seed)
        c=observe_false_break_confirmation("FX-B9",rd,p,decision,scope)
        self.assertEqual((c.h1_index,c.h4_index,c.known_at),(1,1,decision))
        self.assertIsNone(observe_false_break_confirmation("FX-B9",replace(rd,confirm_h4=()),
                          p,decision,scope))

    def test_p463_false_break_quote_is_causal_and_no_chase_or_wide_spread(self):
        from forex_trading.quotes import Quote, QuoteQuality
        from mfx_research.p456_sim_false_break_research import (
            FalseBreakScopePolicy, FalseBreakExecutionPolicy, observe_false_break_entry,
        )
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        exe=FalseBreakExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.110"),D("1.1102"),QuoteQuality.VERIFIED)
        v=observe_false_break_entry("S6",data,p,decision,scope,exe,q)
        self.assertEqual((v.entry,v.spread,v.chase),(D("1.110"),D("0.0002"),D("0.010")))
        for bad in (replace(q,bid=D("1.090"),ask=D("1.0902")),
                    replace(q,ask=D("1.114")),
                    replace(q,event_time_utc=T+timedelta(minutes=30)),
                    replace(q,quality=QuoteQuality.UNVERIFIED)):
            self.assertIsNone(observe_false_break_entry("S6",data,p,decision,scope,exe,bad))
        with self.assertRaises(ValueError):
            observe_false_break_entry("S6",data,p,decision,scope,exe,replace(q,provider="REAL"))

    def test_p464_false_break_cost_risk_has_correct_side_and_structural_stop(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p456_sim_false_break_research import (
            FalseBreakScopePolicy, FalseBreakExecutionPolicy, FalseBreakCostInputs, evaluate_false_break_risk,
        )
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        exe=FalseBreakExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.110"),D("1.1102"),QuoteQuality.VERIFIED)
        supplied=FalseBreakCostInputs(q,SimExitLevels("SIM:EXIT",D("1.140"),D("1.040"),PriceSide.ASK),
                         SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005")))
        v=evaluate_false_break_risk("S6",data,p,decision,scope,exe,supplied)
        self.assertEqual((v.economics.entry_side,v.economics.exit_side),(PriceSide.BID,PriceSide.ASK))
        self.assertGreater(v.economics.experimental_net_risk_reward,D("2"))
        self.assertIsNone(evaluate_false_break_risk("S6",data,p,decision,scope,
                          replace(exe,min_net_r=D("3")),supplied))
        self.assertIsNone(evaluate_false_break_risk("S6",data,p,decision,scope,exe,
                          replace(supplied,exits=replace(supplied.exits,stop_price=D("1.130")))))
        with self.assertRaisesRegex(ValueError,"EXIT_SIDE"):
            evaluate_false_break_risk("S6",data,p,decision,scope,exe,
                                      replace(supplied,exits=replace(supplied.exits,exit_side=PriceSide.BID)))
        self.assertFalse(v.economics.may_trade)

    def test_p465_source_receipt_keeps_fxb9_extension_and_s6_original_anchors(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p456_sim_false_break_research import (
            FalseBreakScopePolicy, FalseBreakExecutionPolicy, FalseBreakCostInputs, compute_false_break_receipt,
        )
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        exe=FalseBreakExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.110"),D("1.1102"),QuoteQuality.VERIFIED)
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        short=FalseBreakCostInputs(q,SimExitLevels("SIM:SHORT",D("1.140"),D("1.040"),PriceSide.ASK),fees)
        long=FalseBreakCostInputs(q,SimExitLevels("SIM:LONG",D("1.080"),D("1.180"),PriceSide.BID),fees)
        a=compute_false_break_receipt("S6",data,p,decision,scope,exe,short)
        b=compute_false_break_receipt("FX-B9",data,p,decision,scope,exe,long)
        self.assertEqual((a.source_scope,a.phase_anchors),("ORIGINAL_FOREX_FROZEN_03",(161,162,163,164)))
        self.assertEqual((b.source_scope,b.phase_anchors),("MFX_APPROVED_DESIGN_ONLY",(None,None,None,None)))
        self.assertEqual(a.phase_flags,(True,True,True,True))
        self.assertEqual(b.phase_flags,(False,False,False,False))
        self.assertFalse(a.numeric_mirror_authorized or b.source_numeric_approved)
        self.assertEqual((a.action,b.action),("NO_SIGNAL","NO_SIGNAL"))
        changed=compute_false_break_receipt("S6",data,p,decision,scope,replace(exe,min_net_r=D("3")),short)
        self.assertNotEqual(a.input_sha256,changed.input_sha256)
        self.assertEqual(changed.phase_flags,(True,True,True,False))

    def test_p466_exact_false_break_rebuild_rejects_forged_scope_and_authority(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p456_sim_false_break_research import (
            FalseBreakScopePolicy, FalseBreakExecutionPolicy, FalseBreakCostInputs,
            compute_false_break_receipt, summarize_false_break_receipt,
        )
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        exe=FalseBreakExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.110"),D("1.1102"),QuoteQuality.VERIFIED)
        supplied=FalseBreakCostInputs(q,SimExitLevels("SIM:EXIT",D("1.140"),D("1.040"),PriceSide.ASK),
                         SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005")))
        a=compute_false_break_receipt("S6",data,p,decision,scope,exe,supplied)
        result=summarize_false_break_receipt(a,"S6",data,p,decision,scope,exe,supplied)
        self.assertEqual((result["observed_phase_count"],result["action"]),(4,"NO_SIGNAL"))
        for forged in (replace(a,phase_anchors=(None,None,None,None)),replace(a,numeric_mirror_authorized=True),
                       replace(a,release_ready=0),replace(a,input_sha256="0"*64)):
            with self.assertRaisesRegex(ValueError,"MISMATCH"):
                summarize_false_break_receipt(forged,"S6",data,p,decision,scope,exe,supplied)

    def test_p467_exact_shared_quote_pair_preserves_source_scope_and_reflected_costs(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p456_sim_false_break_research import (
            FalseBreakScopePolicy, FalseBreakExecutionPolicy, FalseBreakCostInputs,
            compute_paired_false_break_research,
        )
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        exe=FalseBreakExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.110"),D("1.1102"),QuoteQuality.VERIFIED)
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        short=FalseBreakCostInputs(q,SimExitLevels("SIM:SHORT",D("1.140"),D("1.040"),PriceSide.ASK),fees)
        long=FalseBreakCostInputs(q,SimExitLevels("SIM:LONG",D("1.080"),D("1.180"),PriceSide.BID),fees)
        a=compute_paired_false_break_research(data,p,decision,scope,exe,long,short)
        k=D("2.300")
        def mirror(b):
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        rb=BreakRetestBars(*(tuple(mirror(b) for b in rows) for rows in
                             (data.breakout.h4,data.breakout.h1,data.breakout.retest)))
        start=rb.h1[0].key.bar_start_utc
        seed=tuple(bar(Timeframe.H1,start-timedelta(hours=i),"1.220","1.200","1.210") for i in (3,2,1,0))
        rd=replace(data,breakout=rb,confirm_h1=tuple(map(mirror,data.confirm_h1)),
                   confirm_h4=tuple(map(mirror,data.confirm_h4)),range_seed=seed)
        qr=replace(q,bid=k-q.ask,ask=k-q.bid)
        lr=FalseBreakCostInputs(qr,SimExitLevels("SIM:LONG",k-short.exits.stop_price,
                                 k-short.exits.target_price,PriceSide.BID),fees)
        sr=FalseBreakCostInputs(qr,SimExitLevels("SIM:SHORT",k-long.exits.stop_price,
                                 k-long.exits.target_price,PriceSide.ASK),fees)
        b=compute_paired_false_break_research(rd,p,decision,scope,exe,lr,sr)
        self.assertEqual(a.short.phase_flags,b.long.phase_flags)
        self.assertEqual(a.short.risk.economics.experimental_net_risk_reward,
                         b.long.risk.economics.experimental_net_risk_reward)
        self.assertNotEqual(a.short.source_scope,b.long.source_scope)
        self.assertFalse(a.numeric_mirror_authorized or b.numeric_mirror_authorized)
        self.assertFalse(a.dual_confirm_conflict or b.dual_confirm_conflict)
        with self.assertRaisesRegex(ValueError,"SHARED_QUOTE"):
            compute_paired_false_break_research(data,p,decision,scope,exe,long,
                                   replace(short,quote=replace(q,source_revision="SIM:OTHER")))

    def test_p468_paired_false_break_rebuild_rejects_erased_source_distinction(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p456_sim_false_break_research import (
            FalseBreakScopePolicy, FalseBreakExecutionPolicy, FalseBreakCostInputs,
            compute_paired_false_break_research, verify_paired_false_break_research,
        )
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        exe=FalseBreakExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.110"),D("1.1102"),QuoteQuality.VERIFIED)
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        short=FalseBreakCostInputs(q,SimExitLevels("SIM:SHORT",D("1.140"),D("1.040"),PriceSide.ASK),fees)
        long=FalseBreakCostInputs(q,SimExitLevels("SIM:LONG",D("1.080"),D("1.180"),PriceSide.BID),fees)
        a=compute_paired_false_break_research(data,p,decision,scope,exe,long,short)
        self.assertEqual(verify_paired_false_break_research(a,data,p,decision,scope,exe,long,short),a)
        for bad in (replace(a,long=a.short,short=a.long),replace(a,numeric_mirror_authorized=True),
                    replace(a,dual_confirm_conflict=0),replace(a,release_ready=True)):
            with self.assertRaisesRegex(ValueError,"MISMATCH"):
                verify_paired_false_break_research(bad,data,p,decision,scope,exe,long,short)

    def test_p469_false_break_replay_preserves_known_prefix_and_rejects_retroactive_bars(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p456_sim_false_break_research import (
            FalseBreakScopePolicy, FalseBreakExecutionPolicy, FalseBreakCostInputs,
            FalseBreakReplayWindow, replay_false_break_research,
        )
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        exe=FalseBreakExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.110"),D("1.1102"),QuoteQuality.VERIFIED)
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        short=FalseBreakCostInputs(q,SimExitLevels("SIM:SHORT",D("1.140"),D("1.040"),PriceSide.ASK),fees)
        long=FalseBreakCostInputs(q,SimExitLevels("SIM:LONG",D("1.080"),D("1.180"),PriceSide.BID),fees)
        early_at=T+timedelta(minutes=15)
        qe=replace(q,event_time_utc=early_at,first_known_utc=early_at)
        earlier=replace(data,breakout=replace(data.breakout,retest=data.breakout.retest[:1]),
                        confirm_h1=(),confirm_h4=())
        old=FalseBreakReplayWindow(earlier,early_at,replace(long,quote=qe),replace(short,quote=qe))
        new=FalseBreakReplayWindow(data,decision,long,short)
        a,b=replay_false_break_research((old,new),p,scope,exe)
        self.assertEqual(a.short.phase_flags,(True,True,False,False))
        self.assertEqual(b.short.phase_flags,(True,True,True,True))
        self.assertEqual(a.short.watch,b.short.watch)
        edited=replace(data.breakout.retest[0],high=D("1.133"))
        bad=replace(new,data=replace(data,breakout=replace(data.breakout,retest=(edited,)+data.breakout.retest[1:])))
        with self.assertRaisesRegex(ValueError,"HISTORY_REWRITE"):
            replay_false_break_research((old,bad),p,scope,exe)
        with self.assertRaisesRegex(ValueError,"RETROACTIVE"):
            replay_false_break_research((replace(old,decision=T+timedelta(hours=1)),new),p,scope,exe)

    def test_p470_incomplete_or_absent_direction_does_not_bypass_range_source_validation(self):
        from mfx_research.p456_sim_false_break_research import FalseBreakScopePolicy, observe_false_break_scope
        data,p,decision=fixture()
        scope=FalseBreakScopePolicy("SIM:SCOPE",D("0.001"),D("0.040"),2)
        start=data.breakout.h1[0].key.bar_start_utc
        one=bar(Timeframe.H1,start,"1.130","1.110","1.120")
        self.assertIsNone(observe_false_break_scope("FX-B9",replace(data,range_seed=(one,)),p,decision,scope))
        late=replace(one,observation=replace(one.observation,retrieved_at_utc=start+timedelta(seconds=1)))
        with self.assertRaises(ValueError):
            observe_false_break_scope("FX-B9",replace(data,range_seed=(late,)),p,decision,scope)
        mixed=replace(one,observation=replace(one.observation,stream_id="SIM:OTHER"))
        with self.assertRaisesRegex(ValueError,"LINEAGE"):
            observe_false_break_scope("FX-B9",replace(data,range_seed=(mixed,)),p,decision,scope)
