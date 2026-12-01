"""Hermetic E07 momentum continuation fixtures."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest

from forex_trading.market_data import (
    BarCoverage, BarLifecycle, BarSide, MarketBar, MarketBarKey,
    Observation, SourceQuality, Timeframe,
)
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p443_sim_momentum_research import (
    MomentumBars, MomentumPolicy, validate_momentum_windows,
)

D = Decimal
T = datetime(2026, 11, 10, 0, tzinfo=timezone.utc)


def bar(tf, end, high, low, close, opened=None):
    span = {Timeframe.D1: timedelta(days=1),Timeframe.H4: timedelta(hours=4),
            Timeframe.H1: timedelta(hours=1),Timeframe.M15: timedelta(minutes=15)}[tf]
    key=MarketBarKey("SIM:EURUSD",tf,end-span,end,"SIM:UTC-CLOSED","SIM:AGG",BarSide.MID)
    obs=Observation("SIM:OFFLINE","SIM:"+tf.value,"SIM:IN_MEMORY","SIM:REV1",
                    "d"*64,end,end,"SIM:UTC","SYNTHETIC_ONLY")
    return MarketBar(key,obs,1,end,D(opened or close),D(high),D(low),D(close),
                     BarLifecycle.CLOSED,BarCoverage.COMPLETE,SourceQuality.VERIFIED)


def fixture():
    context=(("1.190","1.100","1.150"),("1.220","1.150","1.190"),
             ("1.180","1.130","1.140"),("1.150","1.100","1.110"),
             ("1.125","1.105","1.115"),("1.130","1.110","1.120"),
             ("1.125","1.108","1.112"),("1.127","1.110","1.123"),
             ("1.129","1.114","1.125"))
    h4=tuple(bar(Timeframe.H4,T-timedelta(hours=4*(len(context)-1-i)),*v)
             for i,v in enumerate(context))
    h1=tuple(bar(Timeframe.H1,T-timedelta(hours=len(context)-1-i),*v)
             for i,v in enumerate(context))
    d1=tuple(bar(Timeframe.D1,T-timedelta(days=i),"1.160","1.100","1.125")
             for i in (2,1,0))
    m15=(bar(Timeframe.M15,T+timedelta(minutes=15),"1.129","1.124","1.128","1.125"),
         bar(Timeframe.M15,T+timedelta(minutes=30),"1.134","1.127","1.133","1.128"))
    m15+=tuple(bar(Timeframe.M15,T+timedelta(minutes=15*i),"1.141","1.131","1.138")
               for i in range(3,33))
    later=(("1.137","1.124","1.135"),("1.145","1.134","1.142"))
    ch1=tuple(bar(Timeframe.H1,T+timedelta(hours=i+1),*v) for i,v in enumerate(later))
    ch4=tuple(bar(Timeframe.H4,T+timedelta(hours=4*(i+1)),*v) for i,v in enumerate(later))
    p=MomentumPolicy("SIM:E07",SyntheticPivotParameters("SIM:PIVOT",1,1),9,3,4,96,
                      D("0.5"),D("0.1"),D("0.5"))
    return MomentumBars(d1,h4,h1,m15,ch1,ch4),p,T+timedelta(hours=8)


class MomentumResearchTests(unittest.TestCase):
    def test_p443_exact_prior_sim_d1_h4_h1_and_causal_same_day_windows(self):
        data,p,decision=fixture()
        self.assertEqual(validate_momentum_windows(data,p,decision),T)
        self.assertEqual(validate_momentum_windows(replace(data,m15=data.m15[:2],
                         confirm_h1=(),confirm_h4=()),p,T+timedelta(minutes=30)),T)
        with self.assertRaises(ValueError):
            validate_momentum_windows(data,p,T+timedelta(hours=1))
        with self.assertRaisesRegex(ValueError,"BOUNDED"):
            validate_momentum_windows(replace(data,d1=data.d1[:-1]),p,decision)
        late=replace(data.d1[-1],observation=replace(data.d1[-1].observation,
                     retrieved_at_utc=T+timedelta(seconds=1)))
        with self.assertRaises(ValueError):
            validate_momentum_windows(replace(data,d1=data.d1[:-1]+(late,)),p,decision)
        changed=tuple(replace(b,observation=replace(b.observation,stream_id="SIM:OTHER"))
                      for b in data.confirm_h1)
        with self.assertRaisesRegex(ValueError,"LINEAGE"):
            validate_momentum_windows(replace(data,confirm_h1=changed),p,decision)
        with self.assertRaises(ValueError):
            replace(p,daily_count=True)

    def test_p444_adr_uses_only_prior_synthetic_d1_and_bases_exclude_trigger(self):
        from mfx_research.p443_sim_momentum_research import prior_daily_range, observe_momentum_bases
        data,p,decision=fixture()
        adr=prior_daily_range(data,p,decision)
        self.assertEqual((adr.count,adr.mean_range,adr.cutoff),(3,D("0.060"),T))
        for b in observe_momentum_bases(data,p,decision):
            self.assertEqual((b.upper,b.lower,b.width),(D("1.130"),D("1.108"),D("0.022")))
        changed=replace(data,m15=(replace(data.m15[0],high=D("1.200")),)+data.m15[1:])
        self.assertEqual(prior_daily_range(changed,p,decision),adr)
        self.assertEqual(observe_momentum_bases(changed,p,decision),observe_momentum_bases(data,p,decision))
        self.assertEqual(observe_momentum_bases(data,replace(p,base_adr_fraction=D("0.2")),decision),
                         (None,None))

    def test_p445_directional_context_requires_preknown_pivot_and_nearest_older_obstruction(self):
        from mfx_research.p443_sim_momentum_research import observe_momentum_context
        data,p,decision=fixture()
        ctx=observe_momentum_context("B8",data,p,decision)
        for v in (ctx.h4,ctx.h1):
            self.assertEqual((v.pivot.index,v.pivot.price,v.obstruction.index,v.obstruction.price,v.distance),
                             (5,D("1.130"),1,D("1.220"),D("0.090")))
            self.assertLessEqual(v.pivot.known_at,T)
        self.assertIsNone(observe_momentum_context(
            "B8",data,replace(p,min_space_adr_fraction=D("2")),decision))
        self.assertIsNone(observe_momentum_context("FX-S10",data,p,decision))
        with self.assertRaisesRegex(ValueError,"ONLY_E07"):
            observe_momentum_context("B6",data,p,decision)

    def test_p446_first_bounded_pivot_approach_rejects_missed_break_or_failed_base(self):
        from mfx_research.p443_sim_momentum_research import observe_momentum_watch
        data,p,decision=fixture()
        w=observe_momentum_watch("B8",data,p,decision)
        self.assertEqual((w.index,w.level,w.opposite,w.tolerance,w.known_at),
                         (0,D("1.130"),D("1.108"),D("0.0060"),T+timedelta(minutes=15)))
        self.assertIsNone(observe_momentum_watch(
            "B8",data,replace(p,near_adr_fraction=D("0.01")),decision))
        missed=replace(data.m15[0],high=D("1.134"),close=D("1.133"))
        self.assertIsNone(observe_momentum_watch(
            "B8",replace(data,m15=(missed,)+data.m15[1:]),p,decision))
        broken=replace(data.m15[0],low=D("1.100"))
        self.assertIsNone(observe_momentum_watch(
            "B8",replace(data,m15=(broken,)+data.m15[1:]),p,decision))

    def test_p447_first_actual_closed_cross_requires_causal_watch_and_directional_body(self):
        from mfx_research.p443_sim_momentum_research import MomentumQualityPolicy, observe_momentum_early
        data,p,decision=fixture()
        q=MomentumQualityPolicy("SIM:BODY",D("0.6"))
        early=observe_momentum_early("B8",data,p,decision,q)
        self.assertEqual((early.index,early.close,early.known_at),
                         (1,D("1.133"),T+timedelta(minutes=30)))
        self.assertEqual(early.body_fraction,D("0.005")/D("0.007"))
        self.assertIsNone(observe_momentum_early("B8",data,p,decision,
                          replace(q,min_body_fraction=D("0.9"))))
        weak=replace(data.m15[1],open=D("1.132"))
        self.assertIsNone(observe_momentum_early("B8",replace(data,m15=(data.m15[0],weak)+data.m15[2:]),
                          p,decision,q))
        late=replace(data.m15[0],observation=replace(data.m15[0].observation,
                     retrieved_at_utc=T+timedelta(minutes=16)))
        self.assertIsNone(observe_momentum_early("B8",replace(data,m15=(late,)+data.m15[1:]),
                          p,decision,q))
        with self.assertRaises(ValueError):
            MomentumQualityPolicy("SIM:BODY",D("1.1"))

    def test_p448_confirmation_requires_distinct_later_h1_h4_and_retained_cross(self):
        from mfx_research.p443_sim_momentum_research import MomentumQualityPolicy, observe_momentum_confirmation
        data,p,decision=fixture()
        q=MomentumQualityPolicy("SIM:BODY",D("0.6"))
        conf=observe_momentum_confirmation("B8",data,p,decision,q)
        self.assertEqual((conf.h1_index,conf.h4_index,conf.known_at),(1,1,decision))
        for field in ("confirm_h1","confirm_h4"):
            cut=replace(data,**{field:getattr(data,field)[:1]})
            self.assertIsNone(observe_momentum_confirmation("B8",cut,p,decision,q))
        failed=replace(data.m15[2],low=D("1.129"),open=D("1.130"),close=D("1.130"))
        self.assertIsNone(observe_momentum_confirmation("B8",
                          replace(data,m15=data.m15[:2]+(failed,)+data.m15[3:]),p,decision,q))

    def test_p449_prior_adr_extension_uses_observed_day_only_and_rejects_exhaustion(self):
        from mfx_research.p443_sim_momentum_research import MomentumQualityPolicy, observe_momentum_extension
        data,p,decision=fixture()
        q=MomentumQualityPolicy("SIM:BODY",D("0.6"))
        result=observe_momentum_extension("B8",data,p,decision,q,D("0.5"),D("0.2"))
        self.assertEqual((result.prior_adr,result.day_true_range,result.pivot_extension),
                         (D("0.060"),D("0.017"),D("0.008")))
        self.assertIsNone(observe_momentum_extension("B8",data,p,decision,q,D("0.2"),D("0.2")))
        self.assertIsNone(observe_momentum_extension("B8",data,p,decision,q,D("0.5"),D("0.1")))
        with self.assertRaises(ValueError):
            observe_momentum_extension("B8",data,p,decision,q,D("NaN"),D("0.2"))

    def test_p450_exact_sim_quote_requires_postconfirmation_spread_and_no_chase(self):
        from forex_trading.quotes import Quote, QuoteQuality
        from mfx_research.p443_sim_momentum_research import (
            MomentumQualityPolicy, MomentumExecutionPolicy, observe_momentum_entry,
        )
        data,p,decision=fixture()
        q=MomentumQualityPolicy("SIM:BODY",D("0.6"))
        e=MomentumExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.5"),D("0.2"),D("0.01"),D("1"))
        quote=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.138"),D("1.1382"),QuoteQuality.VERIFIED)
        v=observe_momentum_entry("B8",data,p,decision,q,e,quote)
        self.assertEqual((v.entry,v.chase,v.spread),(D("1.1382"),D("0.0082"),D("0.0002")))
        for bad in (replace(quote,ask=D("1.150")),replace(quote,bid=D("1.137")),
                    replace(quote,event_time_utc=decision-timedelta(seconds=1)),
                    replace(quote,quality=QuoteQuality.UNVERIFIED)):
            self.assertIsNone(observe_momentum_entry("B8",data,p,decision,q,e,bad))
        with self.assertRaises(ValueError):
            observe_momentum_entry("B8",data,p,decision,q,e,replace(quote,provider="REAL"))

    def test_p451_momentum_risk_uses_explicit_net_cost_and_correct_exit_side(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p443_sim_momentum_research import (
            MomentumQualityPolicy, MomentumExecutionPolicy, MomentumCostInputs, evaluate_momentum_risk,
        )
        data,p,decision=fixture()
        q=MomentumQualityPolicy("SIM:BODY",D("0.6"))
        e=MomentumExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.5"),D("0.2"),D("0.01"),D("1"))
        quote=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.138"),D("1.1382"),QuoteQuality.VERIFIED)
        supplied=MomentumCostInputs(quote,SimExitLevels("SIM:EXIT",D("1.110"),D("1.210"),PriceSide.BID),
                         SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005")))
        v=evaluate_momentum_risk("B8",data,p,decision,q,e,supplied)
        self.assertEqual((v.economics.entry_side,v.economics.exit_side),(PriceSide.ASK,PriceSide.BID))
        self.assertGreater(v.economics.experimental_net_risk_reward,D("2"))
        self.assertIsNone(evaluate_momentum_risk("B8",data,p,decision,q,replace(e,min_net_r=D("3")),supplied))
        with self.assertRaises(ValueError):
            evaluate_momentum_risk("B8",data,p,decision,q,e,replace(supplied,
                                  exits=replace(supplied.exits,exit_side=PriceSide.ASK)))
        self.assertFalse(v.economics.may_trade)

    def test_p452_source_anchored_momentum_receipt_binds_costs_without_signal_authority(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p443_sim_momentum_research import (
            MomentumQualityPolicy, MomentumExecutionPolicy, MomentumCostInputs, compute_momentum_receipt,
        )
        data,p,decision=fixture()
        q=MomentumQualityPolicy("SIM:BODY",D("0.6"))
        e=MomentumExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.5"),D("0.2"),D("0.01"),D("1"))
        quote=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.138"),D("1.1382"),QuoteQuality.VERIFIED)
        supplied=MomentumCostInputs(quote,SimExitLevels("SIM:EXIT",D("1.110"),D("1.210"),PriceSide.BID),
                         SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005")))
        a=compute_momentum_receipt("B8",data,p,decision,q,e,supplied)
        self.assertEqual(len(a.phase_anchors),4)
        self.assertEqual(a.phase_flags,(True,True,True,True))
        blocked=compute_momentum_receipt("B8",data,p,decision,q,replace(e,min_net_r=D("3")),supplied)
        self.assertEqual(blocked.phase_flags,(True,True,True,False))
        self.assertNotEqual(a.input_sha256,blocked.input_sha256)
        self.assertEqual((a.action,a.source_numeric_approved,a.release_ready),("NO_SIGNAL",False,False))

    def test_p453_exact_typed_rebuild_rejects_forged_momentum_receipts(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p443_sim_momentum_research import (
            MomentumQualityPolicy, MomentumExecutionPolicy, MomentumCostInputs,
            compute_momentum_receipt, verify_momentum_receipt,
        )
        data,p,decision=fixture()
        q=MomentumQualityPolicy("SIM:BODY",D("0.6"))
        e=MomentumExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.5"),D("0.2"),D("0.01"),D("1"))
        quote=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.138"),D("1.1382"),QuoteQuality.VERIFIED)
        supplied=MomentumCostInputs(quote,SimExitLevels("SIM:EXIT",D("1.110"),D("1.210"),PriceSide.BID),
                         SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005")))
        a=compute_momentum_receipt("B8",data,p,decision,q,e,supplied)
        self.assertEqual(verify_momentum_receipt(a,"B8",data,p,decision,q,e,supplied),a)
        for forged in (replace(a,release_ready=True),replace(a,source_numeric_approved=0),
                       replace(a,input_sha256="0"*64),replace(a,phase_flags=(True,True,True,False))):
            with self.assertRaisesRegex(ValueError,"MISMATCH"):
                verify_momentum_receipt(forged,"B8",data,p,decision,q,e,supplied)

    def test_p454_same_quote_pair_reflects_long_short_without_action(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p443_sim_momentum_research import (
            MomentumQualityPolicy, MomentumExecutionPolicy, MomentumCostInputs, compute_paired_momentum_research,
        )
        data,p,decision=fixture()
        q=MomentumQualityPolicy("SIM:BODY",D("0.6"))
        e=MomentumExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.5"),D("0.2"),D("0.01"),D("1"))
        quote=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.138"),D("1.1382"),QuoteQuality.VERIFIED)
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        long=MomentumCostInputs(quote,SimExitLevels("SIM:LONG",D("1.110"),D("1.210"),PriceSide.BID),fees)
        short=MomentumCostInputs(quote,SimExitLevels("SIM:SHORT",D("1.210"),D("1.110"),PriceSide.ASK),fees)
        a=compute_paired_momentum_research(data,p,decision,q,e,long,short)
        k=D("2.300")
        def mirror(b):
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        reflected=MomentumBars(*(tuple(mirror(b) for b in rows) for rows in
                          (data.d1,data.h4,data.h1,data.m15,data.confirm_h1,data.confirm_h4)))
        qr=replace(quote,bid=k-quote.ask,ask=k-quote.bid)
        lr=MomentumCostInputs(qr,SimExitLevels("SIM:LONG",k-short.exits.stop_price,
                              k-short.exits.target_price,PriceSide.BID),fees)
        sr=MomentumCostInputs(qr,SimExitLevels("SIM:SHORT",k-long.exits.stop_price,
                              k-long.exits.target_price,PriceSide.ASK),fees)
        b=compute_paired_momentum_research(reflected,p,decision,q,e,lr,sr)
        self.assertEqual(a.long.phase_flags,b.short.phase_flags)
        self.assertEqual(a.long.risk.economics.experimental_net_risk_reward,
                         b.short.risk.economics.experimental_net_risk_reward)
        self.assertFalse(a.dual_confirm_conflict or b.dual_confirm_conflict)
        self.assertEqual((a.action,b.action),("NO_SIGNAL","NO_SIGNAL"))
        with self.assertRaisesRegex(ValueError,"SHARED_QUOTE"):
            compute_paired_momentum_research(data,p,decision,q,e,long,
                                   replace(short,quote=replace(quote,source_revision="SIM:OTHER")))

    def test_p455_replay_preserves_earlier_watch_and_rejects_rewritten_or_retroactive_bars(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p443_sim_momentum_research import (
            MomentumQualityPolicy, MomentumExecutionPolicy, MomentumCostInputs,
            MomentumReplayWindow, replay_momentum_research,
        )
        data,p,decision=fixture()
        q=MomentumQualityPolicy("SIM:BODY",D("0.6"))
        e=MomentumExecutionPolicy("SIM:EXEC",timedelta(minutes=2),D("0.5"),D("0.2"),D("0.01"),D("1"))
        quote=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.138"),D("1.1382"),QuoteQuality.VERIFIED)
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        long=MomentumCostInputs(quote,SimExitLevels("SIM:LONG",D("1.110"),D("1.210"),PriceSide.BID),fees)
        short=MomentumCostInputs(quote,SimExitLevels("SIM:SHORT",D("1.210"),D("1.110"),PriceSide.ASK),fees)
        early_at=T+timedelta(minutes=15)
        qe=replace(quote,event_time_utc=early_at,first_known_utc=early_at)
        prior=MomentumReplayWindow(replace(data,m15=data.m15[:1],confirm_h1=(),confirm_h4=()),
                                   early_at,replace(long,quote=qe),replace(short,quote=qe))
        current=MomentumReplayWindow(data,decision,long,short)
        a,b=replay_momentum_research((prior,current),p,q,e)
        self.assertEqual(a.long.phase_flags,(True,True,False,False))
        self.assertEqual(b.long.phase_flags,(True,True,True,True))
        self.assertEqual(a.long.watch,b.long.watch)
        edited=replace(data.m15[0],high=D("1.1295"))
        bad=replace(current,data=replace(data,m15=(edited,)+data.m15[1:]))
        with self.assertRaisesRegex(ValueError,"HISTORY_REWRITE"):
            replay_momentum_research((prior,bad),p,q,e)
        with self.assertRaisesRegex(ValueError,"RETROACTIVE"):
            replay_momentum_research((replace(prior,decision_utc=T+timedelta(hours=1)),current),p,q,e)
