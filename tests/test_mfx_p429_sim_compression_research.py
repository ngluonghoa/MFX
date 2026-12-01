"""Hermetic E06 compression research fixtures."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest

from forex_trading.market_data import (
    BarCoverage, BarLifecycle, BarSide, MarketBar, MarketBarKey,
    Observation, SourceQuality, Timeframe,
)
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p429_sim_compression_research import (
    CompressionBars, CompressionPolicy, validate_compression_windows,
)

D = Decimal
T = datetime(2026, 11, 10, 8, tzinfo=timezone.utc)


def bar(tf, end, high, low, close):
    span = {Timeframe.H4: timedelta(hours=4), Timeframe.H1: timedelta(hours=1),
            Timeframe.M15: timedelta(minutes=15)}[tf]
    key = MarketBarKey("SIM:EURUSD",tf,end-span,end,"SIM:UTC-CLOSED","SIM:AGG",BarSide.MID)
    obs = Observation("SIM:OFFLINE","SIM:"+tf.value,"SIM:IN_MEMORY","SIM:REV1",
                      "c"*64,end,end,"SIM:UTC","SYNTHETIC_ONLY")
    return MarketBar(key,obs,1,end,D(close),D(high),D(low),D(close),
                     BarLifecycle.CLOSED,BarCoverage.COMPLETE,SourceQuality.VERIFIED)


def fixture():
    trend = (("1.090","1.080","1.085"),("1.110","1.090","1.100"),
             ("1.100","1.085","1.095"),("1.120","1.100","1.115"),
             ("1.110","1.095","1.105"),("1.115","1.105","1.110"))
    compression = (("1.130","1.100","1.115"),("1.145","1.112","1.130"),
                   ("1.130","1.105","1.120"),("1.140","1.118","1.135"),
                   ("1.132","1.115","1.125"),("1.137","1.122","1.130"),
                   ("1.134","1.124","1.132"))
    context = trend + compression
    h4=tuple(bar(Timeframe.H4,T-timedelta(hours=4*(len(context)-1-i)),*v)
             for i,v in enumerate(context))
    h1=tuple(bar(Timeframe.H1,T-timedelta(hours=len(context)-1-i),*v)
             for i,v in enumerate(context))
    m15=tuple(bar(Timeframe.M15,T+timedelta(minutes=15*(i+1)),*v)
              for i,v in enumerate((("1.136","1.130","1.135"),("1.141","1.133","1.139"))))
    later=(("1.140","1.130","1.135"),("1.145","1.134","1.142"))
    ch1=tuple(bar(Timeframe.H1,T+timedelta(hours=i+1),*v) for i,v in enumerate(later))
    ch4=tuple(bar(Timeframe.H4,T+timedelta(hours=4*(i+1)),*v) for i,v in enumerate(later))
    policy=CompressionPolicy("SIM:E06",SyntheticPivotParameters("SIM:CONTEXT",1,1),
                             6,7,128,D("0.8"),D("0.2"))
    return CompressionBars(h4,h1,m15,ch1,ch4),policy,T+timedelta(hours=8)


class CompressionResearchTests(unittest.TestCase):
    def test_p429_exact_preknown_compression_and_bounded_future_confirmation_windows(self):
        data,p,decision=fixture()
        self.assertEqual(validate_compression_windows(data,p,decision),T)
        self.assertEqual(validate_compression_windows(replace(data,confirm_h1=(),confirm_h4=()),
                                                      p,T+timedelta(minutes=30)),T)
        with self.assertRaises(ValueError):
            validate_compression_windows(data,p,T+timedelta(hours=1))
        with self.assertRaisesRegex(ValueError,"BOUNDED"):
            validate_compression_windows(replace(data,h4=data.h4[:-1]),p,decision)
        with self.assertRaisesRegex(ValueError,"CONTIGUOUS"):
            validate_compression_windows(replace(data,confirm_h4=data.confirm_h4[1:]),p,decision)
        late=replace(data.h1[-1],observation=replace(data.h1[-1].observation,
                     retrieved_at_utc=T+timedelta(seconds=1)))
        with self.assertRaises(ValueError):
            validate_compression_windows(replace(data,h1=data.h1[:-1]+(late,)),p,decision)
        with self.assertRaises(ValueError):
            replace(p,near_fraction=D("1"))
        with self.assertRaises(ValueError):
            replace(p,trend_count=True)

    def test_p430_confirmations_require_same_timeframe_stream_and_aggregation(self):
        from mfx_research.p429_sim_compression_research import validate_compression_lineage
        data,p,decision=fixture()
        self.assertEqual(validate_compression_lineage(data,p,decision),T)
        changed=tuple(replace(b,observation=replace(b.observation,stream_id="SIM:OTHER"))
                      for b in data.confirm_h1)
        with self.assertRaisesRegex(ValueError,"LINEAGE"):
            validate_compression_lineage(replace(data,confirm_h1=changed),p,decision)
        changed=tuple(replace(b,key=replace(b.key,aggregation_version="SIM:OTHER"))
                      for b in data.confirm_h4)
        with self.assertRaisesRegex(ValueError,"LINEAGE"):
            validate_compression_lineage(replace(data,confirm_h4=changed),p,decision)

    def test_p431_prior_pivots_exclude_compression_and_late_confirmation(self):
        from mfx_research.p429_sim_compression_research import observe_compression_trends
        data,p,decision=fixture()
        h4,h1=observe_compression_trends(data,p,decision)
        self.assertEqual((h4.direction,h1.direction),("UP","UP"))
        for trend,rows in ((h4,data.h4),(h1,data.h1)):
            boundary=rows[p.trend_count].key.bar_start_utc
            self.assertTrue(all(v.known_at<=boundary for v in trend.pivots))
            self.assertEqual(len(trend.pivots),4)
        old=data.h1[5]
        late=replace(old,observation=replace(old.observation,
                     retrieved_at_utc=data.h1[6].key.bar_start_utc+timedelta(seconds=1)))
        self.assertEqual(observe_compression_trends(
            replace(data,h1=data.h1[:5]+(late,)+data.h1[6:]),p,decision)[1].direction,"UNKNOWN")

    def test_p432_both_contexts_need_converging_preknown_pivot_bands(self):
        from mfx_research.p429_sim_compression_research import observe_compression_context
        data,p,decision=fixture()
        ctx=observe_compression_context("B6",data,p,decision)
        for band in (ctx.h4_band,ctx.h1_band):
            self.assertEqual((band.upper.price,band.lower.price,band.previous_width,band.width),
                             (D("1.137"),D("1.115"),D("0.035"),D("0.022")))
        self.assertEqual(ctx.known_at,T)
        self.assertIsNone(observe_compression_context("FX-S9",data,p,decision))
        self.assertIsNone(observe_compression_context(
            "B6",data,replace(p,max_width_fraction=D("0.5")),decision))
        self.assertIsNone(observe_compression_context(
            "B6",replace(data,h4=data.h4[:-2]+(replace(data.h4[-2],high=D("1.150")),data.h4[-1])),
            p,decision))

    def test_p433_watch_requires_first_directional_boundary_approach_and_intact_opposite(self):
        from mfx_research.p429_sim_compression_research import observe_compression_watch
        data,p,decision=fixture()
        watch=observe_compression_watch("B6",data,p,decision)
        self.assertEqual((watch.index,watch.boundary,watch.opposite,watch.tolerance,watch.known_at),
                         (0,D("1.137"),D("1.115"),D("0.0044"),T+timedelta(minutes=15)))
        missed=replace(data.m15[0],high=D("1.141"),close=D("1.139"))
        self.assertIsNone(observe_compression_watch(
            "B6",replace(data,m15=(missed,data.m15[1])),p,decision))
        adverse=replace(data.m15[0],low=D("1.110"))
        self.assertIsNone(observe_compression_watch(
            "B6",replace(data,m15=(adverse,data.m15[1])),p,decision))

    def test_p434_original_long_near_and_short_actual_break_are_not_forced_mirrors(self):
        from mfx_research.p429_sim_compression_research import observe_compression_early
        data,p,decision=fixture()
        long=observe_compression_early("B6",data,p,decision)
        self.assertEqual((long.index,long.kind,long.known_at),
                         (0,"NEAR_UPPER",T+timedelta(minutes=15)))
        def mirror(b):
            k=D("2.300")
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        reflected=CompressionBars(*(tuple(mirror(b) for b in rows)
                      for rows in (data.h4,data.h1,data.m15,data.confirm_h1,data.confirm_h4)))
        short=observe_compression_early("FX-S9",reflected,p,decision)
        self.assertEqual((short.index,short.kind,short.known_at),
                         (1,"CLOSED_BREAK_DOWN",T+timedelta(minutes=30)))
        self.assertNotEqual(long.event_id,short.event_id)
        self.assertIsNone(observe_compression_early(
            "FX-S9",replace(reflected,m15=reflected.m15[:1]),p,decision))
        low_close=replace(data.m15[0],close=D("1.131"))
        changed=observe_compression_early(
            "B6",replace(data,m15=(low_close,data.m15[1])),p,decision)
        self.assertEqual((changed.index,changed.kind),(1,"MICRO_BREAK_UP"))

    def test_p435_confirmation_needs_distinct_later_closed_h1_and_h4_crossings(self):
        from mfx_research.p429_sim_compression_research import observe_compression_confirm
        data,p,decision=fixture()
        confirm=observe_compression_confirm("B6",data,p,decision)
        self.assertEqual((confirm.hourly.index,confirm.four_hour.index,confirm.known_at),
                         (1,1,T+timedelta(hours=8)))
        self.assertIsNone(observe_compression_confirm(
            "B6",replace(data,confirm_h4=data.confirm_h4[:1]),p,decision))
        first=replace(data.confirm_h1[0],close=D("1.139"))
        self.assertIsNone(observe_compression_confirm(
            "B6",replace(data,confirm_h1=(first,data.confirm_h1[1])),p,decision))
        old=data.confirm_h4[0]
        late=replace(old,observation=replace(old.observation,
                     retrieved_at_utc=old.key.bar_end_utc+timedelta(seconds=1)))
        self.assertIsNone(observe_compression_confirm(
            "B6",replace(data,confirm_h4=(late,data.confirm_h4[1])),p,decision))

    def test_p436_causal_sim_quote_enforces_spread_and_side_specific_no_chase(self):
        from forex_trading.quotes import Quote, QuoteQuality
        from mfx_research.p429_sim_compression_research import (
            CompressionCostPolicy, observe_compression_entry_geometry,
        )
        data,p,decision=fixture()
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.1420"),D("1.1422"),QuoteQuality.VERIFIED)
        costs=CompressionCostPolicy("SIM:COST",timedelta(minutes=2),D("0.5"),D("0.1"),D("1"))
        v=observe_compression_entry_geometry("B6",data,p,decision,q,costs)
        self.assertEqual((v.entry,v.chase_distance,v.spread),(D("1.1422"),D("0.0052"),D("0.0002")))
        for blocked in (replace(q,ask=D("1.150")),replace(q,bid=D("1.139")),
                        replace(q,event_time_utc=decision-timedelta(seconds=1)),
                        replace(q,quality=QuoteQuality.UNVERIFIED)):
            self.assertIsNone(observe_compression_entry_geometry("B6",data,p,decision,blocked,costs))
        with self.assertRaises(ValueError):
            observe_compression_entry_geometry("B6",data,p,decision,replace(q,provider="REAL"),costs)

    def test_p437_explicit_sim_net_r_and_correct_bidask_exit_side(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p429_sim_compression_research import (
            CompressionCostPolicy, CompressionCostInputs, evaluate_compression_sim_risk,
        )
        data,p,decision=fixture()
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.1420"),D("1.1422"),QuoteQuality.VERIFIED)
        costs=CompressionCostPolicy("SIM:COST",timedelta(minutes=2),D("0.5"),D("0.1"),D("1"))
        supplied=CompressionCostInputs(q,SimExitLevels("SIM:EXIT",D("1.115"),D("1.200"),PriceSide.BID),
                      SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005")))
        v=evaluate_compression_sim_risk("B6",data,p,decision,costs,supplied)
        self.assertEqual((v.economics.entry_side,v.economics.exit_side),(PriceSide.ASK,PriceSide.BID))
        self.assertGreater(v.economics.experimental_net_risk_reward,D("2"))
        self.assertIsNone(evaluate_compression_sim_risk(
            "B6",data,p,decision,replace(costs,min_net_r=D("3")),supplied))
        with self.assertRaises(ValueError):
            evaluate_compression_sim_risk(
                "B6",data,p,decision,costs,replace(supplied,exits=replace(supplied.exits,exit_side=PriceSide.ASK)))
        self.assertEqual(v.economics.action,"NO_SIGNAL")
        self.assertFalse(v.economics.may_trade)

    def test_p438_e06_exact_source_anchors_and_risk_sensitive_research_receipt(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p429_sim_compression_research import (
            CompressionCostPolicy, CompressionCostInputs, compute_compression_receipt,
        )
        data,p,decision=fixture()
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.1420"),D("1.1422"),QuoteQuality.VERIFIED)
        costs=CompressionCostPolicy("SIM:COST",timedelta(minutes=2),D("0.5"),D("0.1"),D("1"))
        supplied=CompressionCostInputs(q,SimExitLevels("SIM:EXIT",D("1.115"),D("1.200"),PriceSide.BID),
                      SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005")))
        a=compute_compression_receipt("B6",data,p,decision,costs,supplied)
        b=compute_compression_receipt("FX-S9",data,p,decision,costs,replace(supplied,
                       exits=SimExitLevels("SIM:SHORT",D("1.200"),D("1.115"),PriceSide.ASK)))
        self.assertEqual(a.phase_anchors,(73,74,75,76))
        self.assertEqual(b.phase_anchors,(232,233,234,235))
        self.assertEqual(a.phase_flags,(True,True,True,True))
        self.assertEqual(b.phase_flags,(False,False,False,False))
        blocked=compute_compression_receipt("B6",data,p,decision,replace(costs,min_net_r=D("3")),supplied)
        self.assertEqual(blocked.geometry,a.geometry)
        self.assertEqual(blocked.phase_flags,(True,True,True,False))
        self.assertNotEqual(blocked.input_sha256,a.input_sha256)
        self.assertEqual((a.action,a.source_numeric_approved,a.release_ready),("NO_SIGNAL",False,False))

    def test_p439_exact_rebuild_rejects_forged_authority_and_future_even_in_pending_context(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p429_sim_compression_research import (
            CompressionCostPolicy, CompressionCostInputs, compute_compression_receipt,
            summarize_compression_research,
        )
        data,p,decision=fixture()
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.1420"),D("1.1422"),QuoteQuality.VERIFIED)
        costs=CompressionCostPolicy("SIM:COST",timedelta(minutes=2),D("0.5"),D("0.1"),D("1"))
        supplied=CompressionCostInputs(q,SimExitLevels("SIM:EXIT",D("1.115"),D("1.200"),PriceSide.BID),
                      SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005")))
        a=compute_compression_receipt("B6",data,p,decision,costs,supplied)
        summary=summarize_compression_research(a,"B6",data,p,decision,costs,supplied)
        self.assertEqual(summary,{"rule":"B6","observed_phase_count":4,"early_kind":"NEAR_UPPER",
                         "research_only":True,"source_numeric_approved":False,"release_ready":False,"action":"NO_SIGNAL"})
        for forged in (replace(a,phase_flags=(1,1,1,1)),replace(a,action="BUY"),
                       replace(a,source_numeric_approved=0),replace(a,risk=None)):
            with self.assertRaisesRegex(ValueError,"MISMATCH"):
                summarize_compression_research(forged,"B6",data,p,decision,costs,supplied)
        incomplete=replace(data,confirm_h4=())
        future=replace(q,event_time_utc=decision+timedelta(seconds=1),
                       first_known_utc=decision+timedelta(seconds=1))
        with self.assertRaisesRegex(ValueError,"FUTURE_QUOTE"):
            compute_compression_receipt("B6",incomplete,p,decision,costs,replace(supplied,quote=future))
        with self.assertRaisesRegex(ValueError,"EXIT_SIDE"):
            compute_compression_receipt("FX-S9",data,p,decision,costs,supplied)

    def test_p440_shared_quote_pair_and_reflection_keep_original_early_asymmetry(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p429_sim_compression_research import (
            CompressionCostPolicy, CompressionCostInputs, compute_paired_compression_research,
        )
        data,p,decision=fixture()
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.1420"),D("1.1422"),QuoteQuality.VERIFIED)
        costs=CompressionCostPolicy("SIM:COST",timedelta(minutes=2),D("0.5"),D("0.1"),D("1"))
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        long=CompressionCostInputs(q,SimExitLevels("SIM:LONG",D("1.115"),D("1.200"),PriceSide.BID),fees)
        short=CompressionCostInputs(q,SimExitLevels("SIM:SHORT",D("1.200"),D("1.115"),PriceSide.ASK),fees)
        a=compute_paired_compression_research(data,p,decision,costs,long,short)
        k=D("2.300")
        def mirror(b):
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        reflected=CompressionBars(*(tuple(mirror(b) for b in rows)
                      for rows in (data.h4,data.h1,data.m15,data.confirm_h1,data.confirm_h4)))
        qr=replace(q,bid=k-q.ask,ask=k-q.bid)
        longr=CompressionCostInputs(qr,SimExitLevels("SIM:LONG",k-short.exits.stop_price,
                                       k-short.exits.target_price,PriceSide.BID),fees)
        shortr=CompressionCostInputs(qr,SimExitLevels("SIM:SHORT",k-long.exits.stop_price,
                                       k-long.exits.target_price,PriceSide.ASK),fees)
        b=compute_paired_compression_research(reflected,p,decision,costs,longr,shortr)
        self.assertEqual(a.long.phase_flags,b.short.phase_flags)
        self.assertEqual((a.long.early.kind,b.short.early.kind),("NEAR_UPPER","CLOSED_BREAK_DOWN"))
        self.assertEqual(a.long.risk.economics.experimental_net_risk_reward,
                         b.short.risk.economics.experimental_net_risk_reward)
        self.assertTrue(a.original_early_asymmetry_retained and b.original_early_asymmetry_retained)
        self.assertFalse(a.dual_confirm_conflict or b.dual_confirm_conflict)
        self.assertEqual((a.action,b.action),("NO_SIGNAL","NO_SIGNAL"))
        with self.assertRaisesRegex(ValueError,"SHARED_QUOTE"):
            compute_paired_compression_research(data,p,decision,costs,long,
                                  replace(short,quote=replace(q,source_revision="SIM:OTHER")))

    def test_p441_exact_paired_rebuild_rejects_reversed_sides_and_erased_asymmetry(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p429_sim_compression_research import (
            CompressionCostPolicy, CompressionCostInputs, compute_paired_compression_research,
            verify_paired_compression_research,
        )
        data,p,decision=fixture()
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.1420"),D("1.1422"),QuoteQuality.VERIFIED)
        costs=CompressionCostPolicy("SIM:COST",timedelta(minutes=2),D("0.5"),D("0.1"),D("1"))
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        long=CompressionCostInputs(q,SimExitLevels("SIM:LONG",D("1.115"),D("1.200"),PriceSide.BID),fees)
        short=CompressionCostInputs(q,SimExitLevels("SIM:SHORT",D("1.200"),D("1.115"),PriceSide.ASK),fees)
        a=compute_paired_compression_research(data,p,decision,costs,long,short)
        self.assertEqual(verify_paired_compression_research(a,data,p,decision,costs,long,short),a)
        for forged in (replace(a,long=a.short,short=a.long),
                       replace(a,original_early_asymmetry_retained=False),
                       replace(a,dual_confirm_conflict=0),replace(a,release_ready=True)):
            with self.assertRaisesRegex(ValueError,"MISMATCH"):
                verify_paired_compression_research(forged,data,p,decision,costs,long,short)

    def test_p442_multiframe_replay_retains_known_prefix_and_rejects_retroactive_admission(self):
        from forex_trading.quotes import Quote, QuoteQuality, PriceSide
        from mfx_research.bidask_cost_aware_sim_risk import SimExitLevels, SimPerUnitCosts
        from mfx_research.p429_sim_compression_research import (
            CompressionCostPolicy, CompressionCostInputs, CompressionReplayWindow, replay_compression_research,
        )
        data,p,decision=fixture()
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.1420"),D("1.1422"),QuoteQuality.VERIFIED)
        costs=CompressionCostPolicy("SIM:COST",timedelta(minutes=2),D("0.5"),D("0.1"),D("1"))
        fees=SimPerUnitCosts("SIM:FEES",D("0.0001"),D("0.0001"),D("0.00005"),D("0.00005"))
        long=CompressionCostInputs(q,SimExitLevels("SIM:LONG",D("1.115"),D("1.200"),PriceSide.BID),fees)
        short=CompressionCostInputs(q,SimExitLevels("SIM:SHORT",D("1.200"),D("1.115"),PriceSide.ASK),fees)
        early_at=T+timedelta(minutes=15)
        early_quote=replace(q,event_time_utc=early_at,first_known_utc=early_at)
        prior=CompressionReplayWindow(replace(data,m15=data.m15[:1],confirm_h1=(),confirm_h4=()),
                                      early_at,replace(long,quote=early_quote),replace(short,quote=early_quote))
        current=CompressionReplayWindow(data,decision,long,short)
        a,b=replay_compression_research((prior,current),p,costs)
        self.assertEqual(a.long.phase_flags,(True,True,True,False))
        self.assertEqual(b.long.phase_flags,(True,True,True,True))
        self.assertEqual(a.long.early,b.long.early)
        edited=replace(data.m15[0],high=D("1.1365"))
        bad=replace(current,data=replace(data,m15=(edited,data.m15[1])))
        with self.assertRaisesRegex(ValueError,"HISTORY_REWRITE"):
            replay_compression_research((prior,bad),p,costs)
        with self.assertRaisesRegex(ValueError,"RETROACTIVE"):
            replay_compression_research((replace(prior,decision_utc=T+timedelta(hours=1)),current),p,costs)
