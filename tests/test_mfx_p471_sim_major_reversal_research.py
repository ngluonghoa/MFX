"""Hermetic E01 major reversal synthetic fixtures."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest

from forex_trading.market_data import (
    BarCoverage, BarLifecycle, BarSide, MarketBar, MarketBarKey,
    Observation, SourceQuality, Timeframe,
)
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p471_sim_major_reversal_research import (
    MajorReversalBars, MajorReversalPolicy, validate_major_reversal_inputs,
)

D=Decimal
T=datetime(2026,11,10,0,tzinfo=timezone.utc)


def bar(tf,end,high,low,close):
    span={Timeframe.D1:timedelta(days=1),Timeframe.H4:timedelta(hours=4),
          Timeframe.H1:timedelta(hours=1),Timeframe.M15:timedelta(minutes=15)}[tf]
    key=MarketBarKey("SIM:EURUSD",tf,end-span,end,"SIM:UTC-CLOSED","SIM:AGG",BarSide.MID)
    obs=Observation("SIM:OFFLINE","SIM:"+tf.value,"SIM:IN_MEMORY","SIM:REV1",
                    "a"*64,end,end,"SIM:UTC","SYNTHETIC_ONLY")
    return MarketBar(key,obs,1,end,D(close),D(high),D(low),D(close),
                     BarLifecycle.CLOSED,BarCoverage.COMPLETE,SourceQuality.VERIFIED)


def fixture():
    trend=(("1.220","1.190","1.210"),("1.230","1.200","1.220"),
           ("1.215","1.180","1.190"),("1.220","1.190","1.205"),
           ("1.205","1.170","1.180"),("1.210","1.180","1.200"),
           ("1.200","1.175","1.185"))
    daily=tuple(bar(Timeframe.D1,T-timedelta(days=len(trend)-1-i),*x) for i,x in enumerate(trend))
    h4=tuple(bar(Timeframe.H4,T-timedelta(hours=4*(len(trend)-1-i)),*x) for i,x in enumerate(trend))
    h1=tuple(bar(Timeframe.H1,T-timedelta(hours=3-i),"1.194","1.175","1.185") for i in range(4))
    m15=(bar(Timeframe.M15,T+timedelta(minutes=15),"1.180","1.168","1.171"),
         bar(Timeframe.M15,T+timedelta(minutes=30),"1.190","1.170","1.184"))
    confirm=(("1.215","1.170","1.205"),("1.230","1.190","1.225"),
             ("1.225","1.185","1.212"),("1.235","1.205","1.230"))
    ch4=tuple(bar(Timeframe.H4,T+timedelta(hours=4*(i+1)),*x) for i,x in enumerate(confirm))
    cd=tuple(bar(Timeframe.D1,T+timedelta(days=i+1),*x) for i,x in enumerate(confirm))
    p=MajorReversalPolicy("SIM:E01",SyntheticPivotParameters("SIM:PIVOT",1,1),7,3,96,8)
    return MajorReversalBars(daily,h4,h1,m15,ch4,cd),p,T+timedelta(days=4)


class MajorReversalResearchTests(unittest.TestCase):
    def test_p471_exact_prior_sim_d1_h4_h1_and_post_context_lineage(self):
        data,p,decision=fixture()
        self.assertEqual(validate_major_reversal_inputs(data,p,decision),T)
        self.assertEqual(validate_major_reversal_inputs(replace(data,confirm_h4=(),confirm_d1=()),
                         p,T+timedelta(minutes=30)),T)
        with self.assertRaises(ValueError):
            validate_major_reversal_inputs(data,p,T+timedelta(days=1))
        with self.assertRaisesRegex(ValueError,"BOUNDED"):
            validate_major_reversal_inputs(replace(data,d1=data.d1[:-1]),p,decision)
        mixed=tuple(replace(b,observation=replace(b.observation,stream_id="SIM:OTHER"))
                    for b in data.confirm_d1)
        with self.assertRaisesRegex(ValueError,"LINEAGE"):
            validate_major_reversal_inputs(replace(data,confirm_d1=mixed),p,decision)
        late=replace(data.d1[-1],observation=replace(data.d1[-1].observation,
                     retrieved_at_utc=T+timedelta(seconds=1)))
        with self.assertRaises(ValueError):
            validate_major_reversal_inputs(replace(data,d1=data.d1[:-1]+(late,)),p,decision)
        with self.assertRaises(ValueError):
            replace(p,context_count=True)

    def test_p472_prior_d1_h4_trends_use_only_confirmed_causal_pivots(self):
        from mfx_research.p471_sim_major_reversal_research import observe_major_trends
        data,p,decision=fixture()
        for v in observe_major_trends(data,p,decision):
            self.assertEqual(v.direction,"DOWN")
            self.assertEqual(tuple(x.price for x in v.pivots if x.kind=="LOW"),(D("1.180"),D("1.170")))
            self.assertEqual(tuple(x.price for x in v.pivots if x.kind=="HIGH"),(D("1.230"),D("1.220"),D("1.210")))
            self.assertTrue(all(x.known_at<=T for x in v.pivots))
        wider=replace(p,pivot=replace(p.pivot,left_bars=2,right_bars=2),context_count=8)
        with self.assertRaises(ValueError):
            observe_major_trends(data,wider,decision)

    def test_p473_prior_day_extreme_and_h1_tr_bind_structural_support(self):
        from mfx_research.p471_sim_major_reversal_research import MajorLevelPolicy, observe_major_structure
        data,p,decision=fixture()
        levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
        c=observe_major_structure("B1",data,p,decision,levels)
        self.assertEqual((c.level,c.prior_day_extreme,c.h1_mean_tr,c.d1_bos,c.h4_bos),
                         (D("1.170"),D("1.175"),D("0.019"),D("1.210"),D("1.210")))
        self.assertIsNone(observe_major_structure("S1",data,p,decision,levels))
        self.assertIsNone(observe_major_structure("B1",data,p,decision,
                          replace(levels,prior_day_tr_multiple=D("0.1"))))
        changed=replace(data,m15=(replace(data.m15[0],high=D("1.300")),)+data.m15[1:])
        self.assertEqual(observe_major_structure("B1",changed,p,decision,levels),c)

    def test_p474_bottom_reaction_and_top_failed_extension_are_distinct(self):
        from mfx_research.p471_sim_major_reversal_research import (
            MajorLevelPolicy, MajorWatchPolicy, observe_major_watch,
        )
        data,p,decision=fixture()
        levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
        watch=MajorWatchPolicy("SIM:WATCH",D("0.5"),D("0.5"),D("0.2"))
        a=observe_major_watch("B1",data,p,decision,levels,watch)
        self.assertEqual((a.index,a.kind,a.extreme,a.micro_level,a.invalidation),
                         (0,"BOTTOM_SWEEP",D("1.168"),D("1.180"),D("1.1605")))
        k=D("2.300")
        def mirror(b):
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        rd=MajorReversalBars(*(tuple(map(mirror,rows)) for rows in
                        (data.d1,data.h4,data.h1,data.m15,data.confirm_h4,data.confirm_d1)))
        b=observe_major_watch("S1",rd,p,decision,levels,watch)
        self.assertEqual((b.index,b.kind,b.extreme), (0,"TOP_FAILED_EXTENSION",D("1.132")))
        self.assertIsNone(observe_major_watch("S1",rd,p,decision,levels,
                          replace(watch,min_top_wick_fraction=D("0.9"))))
        bad=replace(data,m15=(replace(data.m15[0],low=D("1.150")),)+data.m15[1:])
        self.assertIsNone(observe_major_watch("B1",bad,p,decision,levels,watch))

    def test_p475_closed_early_reclaim_or_choch_requires_preknown_watch(self):
        from mfx_research.p471_sim_major_reversal_research import (
            MajorLevelPolicy, MajorWatchPolicy, observe_major_early,
        )
        data,p,decision=fixture()
        levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
        watch=MajorWatchPolicy("SIM:WATCH",D("0.5"),D("0.5"),D("0.2"))
        e=observe_major_early("B1",data,p,decision,levels,watch)
        self.assertEqual((e.index,e.kind,e.close,e.known_at),
                         (1,"CHOCH_UP",D("1.184"),T+timedelta(minutes=30)))
        first=replace(data.m15[0],open=D("1.169"),close=D("1.169"))
        reclaim=observe_major_early("B1",replace(data,m15=(first,)+data.m15[1:]),p,decision,levels,watch)
        self.assertEqual(reclaim.kind,"CLOSED_RECLAIM_UP")
        late=replace(data.m15[0],observation=replace(data.m15[0].observation,
                     retrieved_at_utc=T+timedelta(minutes=16)))
        self.assertIsNone(observe_major_early("B1",replace(data,m15=(late,)+data.m15[1:]),
                          p,decision,levels,watch))
        k=D("2.300")
        def mirror(b):
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        rd=MajorReversalBars(*(tuple(map(mirror,rows)) for rows in
                         (data.d1,data.h4,data.h1,data.m15,data.confirm_h4,data.confirm_d1)))
        self.assertEqual(observe_major_early("S1",rd,p,decision,levels,watch).kind,"CHOCH_DOWN")

    def test_p476_both_htf_bos_require_later_actual_cross_and_bind_event_identity(self):
        from mfx_research.p471_sim_major_reversal_research import (
            MajorLevelPolicy, MajorWatchPolicy, observe_major_bos,
        )
        data,p,decision=fixture()
        levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
        watch=MajorWatchPolicy("SIM:WATCH",D("0.5"),D("0.5"),D("0.2"))
        b=observe_major_bos("B1",data,p,decision,levels,watch)
        self.assertEqual((b.daily.index,b.four_hour.index,b.daily.level),(1,1,D("1.210")))
        self.assertEqual((b.daily.known_at,b.four_hour.known_at),(T+timedelta(days=2),T+timedelta(hours=8)))
        self.assertNotEqual(b.daily.event_id,b.four_hour.event_id)
        premature=replace(data.confirm_h4[0],open=D("1.212"),close=D("1.212"))
        bad=replace(data,confirm_h4=(premature,)+data.confirm_h4[1:])
        self.assertIsNone(observe_major_bos("B1",bad,p,decision,levels,watch))
        self.assertIsNone(observe_major_bos("B1",replace(data,confirm_d1=data.confirm_d1[:1]),p,
                          decision,levels,watch))

    def test_p477_major_confirmation_requires_right_bar_known_hl_or_lh_on_both_frames(self):
        from mfx_research.p471_sim_major_reversal_research import (
            MajorLevelPolicy, MajorWatchPolicy, observe_major_confirmation,
        )
        data,p,decision=fixture()
        levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
        watch=MajorWatchPolicy("SIM:WATCH",D("0.5"),D("0.5"),D("0.2"))
        c=observe_major_confirmation("B1",data,p,decision,levels,watch)
        self.assertEqual((c.daily.pivot.kind,c.daily.pivot.price,c.daily.pivot.index,c.known_at),
                         ("LOW",D("1.185"),2,decision))
        self.assertEqual(c.four_hour.pivot.price,D("1.185"))
        for field in ("confirm_d1","confirm_h4"):
            partial=replace(data,**{field:getattr(data,field)[:-1]})
            self.assertIsNone(observe_major_confirmation("B1",partial,p,decision,levels,watch))
        late=replace(data.confirm_d1[-1],observation=replace(data.confirm_d1[-1].observation,
                     retrieved_at_utc=decision+timedelta(seconds=1)))
        with self.assertRaises(ValueError):
            observe_major_confirmation("B1",replace(data,confirm_d1=data.confirm_d1[:-1]+(late,)),
                                        p,decision,levels,watch)
        k=D("2.300")
        def mirror(b):
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        rd=MajorReversalBars(*(tuple(map(mirror,rows)) for rows in
                         (data.d1,data.h4,data.h1,data.m15,data.confirm_h4,data.confirm_d1)))
        c=observe_major_confirmation("S1",rd,p,decision,levels,watch)
        self.assertEqual((c.daily.pivot.kind,c.daily.pivot.price,c.known_at),("HIGH",D("1.115"),decision))

    def test_p478_major_entry_requires_post_hl_quote_no_chase_and_spread(self):
        from forex_trading.quotes import Quote, QuoteQuality
        from mfx_research.p471_sim_major_reversal_research import (
            MajorLevelPolicy, MajorWatchPolicy, MajorExecutionPolicy, observe_major_entry,
        )
        data,p,decision=fixture()
        levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
        watch=MajorWatchPolicy("SIM:WATCH",D("0.5"),D("0.5"),D("0.2"))
        exe=MajorExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("1.5"),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.230"),D("1.2302"),QuoteQuality.VERIFIED)
        a=observe_major_entry("B1",data,p,decision,levels,watch,exe,q)
        self.assertEqual((a.entry,a.chase,a.spread,a.structural_stop),
                         (D("1.2302"),D("0.0202"),D("0.0002"),D("1.185")))
        for bad in (replace(q,ask=D("1.260")),replace(q,bid=D("1.225")),
                    replace(q,event_time_utc=decision-timedelta(seconds=1)),
                    replace(q,quality=QuoteQuality.UNVERIFIED)):
            self.assertIsNone(observe_major_entry("B1",data,p,decision,levels,watch,exe,bad))
        with self.assertRaises(ValueError):
            observe_major_entry("B1",data,p,decision,levels,watch,exe,replace(q,provider="REAL"))

    def test_p479_major_net_r_uses_exit_side_costs_and_structural_stop(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p471_sim_major_reversal_research import (
            MajorLevelPolicy, MajorWatchPolicy, MajorExecutionPolicy, MajorCostInputs, evaluate_major_risk,
        )
        data,p,decision=fixture()
        levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
        watch=MajorWatchPolicy("SIM:WATCH",D("0.5"),D("0.5"),D("0.2"))
        exe=MajorExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("1.5"),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.230"),D("1.2302"),QuoteQuality.VERIFIED)
        supplied=MajorCostInputs(q,SimExitLevels("SIM:EXIT",D("1.180"),D("1.350"),PriceSide.BID),
                         SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005")))
        a=evaluate_major_risk("B1",data,p,decision,levels,watch,exe,supplied)
        self.assertEqual((a.economics.entry_side,a.economics.exit_side),(PriceSide.ASK,PriceSide.BID))
        self.assertGreater(a.economics.experimental_net_risk_reward,D("2"))
        self.assertIsNone(evaluate_major_risk("B1",data,p,decision,levels,watch,
                         replace(exe,min_net_r=D("3")),supplied))
        self.assertIsNone(evaluate_major_risk("B1",data,p,decision,levels,watch,exe,
                         replace(supplied,exits=replace(supplied.exits,stop_price=D("1.190")))))
        with self.assertRaisesRegex(ValueError,"EXIT_SIDE"):
            evaluate_major_risk("B1",data,p,decision,levels,watch,exe,
                                replace(supplied,exits=replace(supplied.exits,exit_side=PriceSide.ASK)))
        self.assertFalse(a.economics.may_trade)

    def test_p480_major_receipt_exact_original_anchors_and_no_signal_authority(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p471_sim_major_reversal_research import (
            MajorLevelPolicy, MajorWatchPolicy, MajorExecutionPolicy, MajorCostInputs, compute_major_receipt,
        )
        data,p,decision=fixture()
        levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
        watch=MajorWatchPolicy("SIM:WATCH",D("0.5"),D("0.5"),D("0.2"))
        exe=MajorExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("1.5"),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.230"),D("1.2302"),QuoteQuality.VERIFIED)
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        long=MajorCostInputs(q,SimExitLevels("SIM:LONG",D("1.180"),D("1.350"),PriceSide.BID),fees)
        short=MajorCostInputs(q,SimExitLevels("SIM:SHORT",D("1.280"),D("1.110"),PriceSide.ASK),fees)
        a=compute_major_receipt("B1",data,p,decision,levels,watch,exe,long)
        b=compute_major_receipt("S1",data,p,decision,levels,watch,exe,short)
        self.assertEqual((a.phase_anchors,b.phase_anchors),((18,19,20,21),(106,107,108,109)))
        self.assertEqual((a.phase_flags,b.phase_flags),((True,True,True,True),(False,False,False,False)))
        self.assertEqual((a.action,b.action),("NO_SIGNAL","NO_SIGNAL"))
        self.assertFalse(a.source_numeric_approved or a.numeric_mirror_authorized or a.release_ready)
        changed=compute_major_receipt("B1",data,p,decision,levels,watch,replace(exe,min_net_r=D("3")),long)
        self.assertNotEqual(a.input_sha256,changed.input_sha256)
        self.assertEqual(changed.phase_flags,(True,True,True,False))

    def test_p481_rebuild_rejects_forged_major_phase_anchors_and_authority(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p471_sim_major_reversal_research import (
            MajorLevelPolicy, MajorWatchPolicy, MajorExecutionPolicy, MajorCostInputs,
            compute_major_receipt, summarize_major_receipt,
        )
        data,p,decision=fixture()
        levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
        watch=MajorWatchPolicy("SIM:WATCH",D("0.5"),D("0.5"),D("0.2"))
        exe=MajorExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("1.5"),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.230"),D("1.2302"),QuoteQuality.VERIFIED)
        supplied=MajorCostInputs(q,SimExitLevels("SIM:LONG",D("1.180"),D("1.350"),PriceSide.BID),
                         SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005")))
        a=compute_major_receipt("B1",data,p,decision,levels,watch,exe,supplied)
        result=summarize_major_receipt(a,"B1",data,p,decision,levels,watch,exe,supplied)
        self.assertEqual((result["observed_phase_count"],result["action"]),(4,"NO_SIGNAL"))
        for forged in (replace(a,phase_anchors=(106,107,108,109)),replace(a,release_ready=0),
                       replace(a,numeric_mirror_authorized=True),replace(a,input_sha256="0"*64)):
            with self.assertRaisesRegex(ValueError,"MISMATCH"):
                summarize_major_receipt(forged,"B1",data,p,decision,levels,watch,exe,supplied)

    def test_p482_major_pair_reflects_economics_not_original_watch_or_numeric_approval(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p471_sim_major_reversal_research import (
            MajorLevelPolicy, MajorWatchPolicy, MajorExecutionPolicy, MajorCostInputs,
            compute_paired_major_research,
        )
        data,p,decision=fixture()
        levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
        watch=MajorWatchPolicy("SIM:WATCH",D("0.5"),D("0.5"),D("0.2"))
        exe=MajorExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("1.5"),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.230"),D("1.2302"),QuoteQuality.VERIFIED)
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        long=MajorCostInputs(q,SimExitLevels("SIM:LONG",D("1.180"),D("1.350"),PriceSide.BID),fees)
        short=MajorCostInputs(q,SimExitLevels("SIM:SHORT",D("1.280"),D("1.110"),PriceSide.ASK),fees)
        a=compute_paired_major_research(data,p,decision,levels,watch,exe,long,short)
        k=D("2.300")
        def mirror(b):
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        rd=MajorReversalBars(*(tuple(map(mirror,rows)) for rows in
                         (data.d1,data.h4,data.h1,data.m15,data.confirm_h4,data.confirm_d1)))
        qr=replace(q,bid=k-q.ask,ask=k-q.bid)
        lr=MajorCostInputs(qr,SimExitLevels("SIM:LONG",k-short.exits.stop_price,
                           k-short.exits.target_price,PriceSide.BID),fees)
        sr=MajorCostInputs(qr,SimExitLevels("SIM:SHORT",k-long.exits.stop_price,
                           k-long.exits.target_price,PriceSide.ASK),fees)
        b=compute_paired_major_research(rd,p,decision,levels,watch,exe,lr,sr)
        self.assertEqual(a.long.phase_flags,b.short.phase_flags)
        self.assertEqual(a.long.risk.economics.experimental_net_risk_reward,
                         b.short.risk.economics.experimental_net_risk_reward)
        self.assertEqual((a.long.watch.kind,b.short.watch.kind),("BOTTOM_SWEEP","TOP_FAILED_EXTENSION"))
        self.assertFalse(a.numeric_mirror_authorized or b.numeric_mirror_authorized)
        self.assertFalse(a.dual_confirm_conflict or b.dual_confirm_conflict)
        with self.assertRaisesRegex(ValueError,"SHARED_QUOTE"):
            compute_paired_major_research(data,p,decision,levels,watch,exe,long,
                               replace(short,quote=replace(q,source_revision="SIM:OTHER")))

    def test_p483_paired_major_receipt_rebuild_rejects_swapped_labels_and_authority(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p471_sim_major_reversal_research import (
            MajorLevelPolicy, MajorWatchPolicy, MajorExecutionPolicy, MajorCostInputs,
            compute_paired_major_research, verify_paired_major_research,
        )
        data,p,decision=fixture()
        levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
        watch=MajorWatchPolicy("SIM:WATCH",D("0.5"),D("0.5"),D("0.2"))
        exe=MajorExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("1.5"),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.230"),D("1.2302"),QuoteQuality.VERIFIED)
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        long=MajorCostInputs(q,SimExitLevels("SIM:LONG",D("1.180"),D("1.350"),PriceSide.BID),fees)
        short=MajorCostInputs(q,SimExitLevels("SIM:SHORT",D("1.280"),D("1.110"),PriceSide.ASK),fees)
        a=compute_paired_major_research(data,p,decision,levels,watch,exe,long,short)
        self.assertEqual(verify_paired_major_research(a,data,p,decision,levels,watch,exe,long,short),a)
        for bad in (replace(a,long=a.short,short=a.long),replace(a,numeric_mirror_authorized=True),
                    replace(a,dual_confirm_conflict=0),replace(a,release_ready=True)):
            with self.assertRaisesRegex(ValueError,"MISMATCH"):
                verify_paired_major_research(bad,data,p,decision,levels,watch,exe,long,short)

    def test_p484_major_replay_preserves_preknown_watch_and_rejects_retroactive_d1_h4(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p471_sim_major_reversal_research import (
            MajorLevelPolicy, MajorWatchPolicy, MajorExecutionPolicy, MajorCostInputs,
            MajorReplayWindow, replay_major_research,
        )
        data,p,decision=fixture()
        levels=MajorLevelPolicy("SIM:LEVEL",D("0.5"))
        watch=MajorWatchPolicy("SIM:WATCH",D("0.5"),D("0.5"),D("0.2"))
        exe=MajorExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("1.5"),D("0.1"),D("1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.230"),D("1.2302"),QuoteQuality.VERIFIED)
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        long=MajorCostInputs(q,SimExitLevels("SIM:LONG",D("1.180"),D("1.350"),PriceSide.BID),fees)
        short=MajorCostInputs(q,SimExitLevels("SIM:SHORT",D("1.280"),D("1.110"),PriceSide.ASK),fees)
        early_at=T+timedelta(minutes=15)
        qe=replace(q,event_time_utc=early_at,first_known_utc=early_at)
        earlier=replace(data,m15=data.m15[:1],confirm_h4=(),confirm_d1=())
        old=MajorReplayWindow(earlier,early_at,replace(long,quote=qe),replace(short,quote=qe))
        new=MajorReplayWindow(data,decision,long,short)
        a,b=replay_major_research((old,new),p,levels,watch,exe)
        self.assertEqual(a.long.phase_flags,(True,True,False,False))
        self.assertEqual(b.long.phase_flags,(True,True,True,True))
        self.assertEqual(a.long.watch,b.long.watch)
        edit=replace(data.m15[0],high=D("1.181"))
        bad=replace(new,data=replace(data,m15=(edit,)+data.m15[1:]))
        with self.assertRaisesRegex(ValueError,"HISTORY_REWRITE"):
            replay_major_research((old,bad),p,levels,watch,exe)
        with self.assertRaisesRegex(ValueError,"RETROACTIVE"):
            replay_major_research((replace(old,decision=T+timedelta(days=1)),new),p,levels,watch,exe)
