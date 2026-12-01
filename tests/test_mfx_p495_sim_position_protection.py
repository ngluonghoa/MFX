"""Offline protective role and position fixtures; no real account data."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import unittest
from forex_trading.quotes import Quote,QuoteQuality
from mfx_research.confirmed_swings import SyntheticPivotParameters
from forex_trading.market_data import (BarCoverage,BarLifecycle,BarSide,MarketBar,MarketBarKey,Observation,SourceQuality,Timeframe)

from mfx_research.p495_sim_position_protection import SimOpenProtectionPosition,observe_sim_protection_role,SimProtectionBars,validate_sim_protection_context,observe_sim_protection_regime,SimProtectionLevelPolicy,observe_sim_protection_level,observe_sim_protection_approach,observe_sim_protection_micro,SimProtectionQuotePolicy,observe_sim_protection_quote,observe_sim_protection_warning,compute_sim_protection_receipt,verify_sim_protection_receipt,compute_paired_sim_protection,verify_paired_sim_protection,ProtectionReplayWindow,replay_sim_protection

D=Decimal
T=datetime(2026,11,10,0,tzinfo=timezone.utc)


def position():
    return SimOpenProtectionPosition("SIM:POSITION","SIM:EURUSD","LONG",T,T,D("1.100"),D("1.200"))


def bar(tf,end,high,low,close):
    span={Timeframe.H4:timedelta(hours=4),Timeframe.H1:timedelta(hours=1),
          Timeframe.M15:timedelta(minutes=15)}[tf]
    key=MarketBarKey("SIM:EURUSD",tf,end-span,end,"SIM:UTC-CLOSED","SIM:AGG",BarSide.MID)
    obs=Observation("SIM:OFFLINE","SIM:"+tf.value,"SIM:IN_MEMORY","SIM:REV1",
                    "e"*64,end,end,"SIM:UTC","SYNTHETIC_ONLY")
    return MarketBar(key,obs,1,end,D(close),D(high),D(low),D(close),
                     BarLifecycle.CLOSED,BarCoverage.COMPLETE,SourceQuality.VERIFIED)


def fixture():
    trend=(("1.150","1.120","1.140"),("1.160","1.110","1.120"),
           ("1.170","1.140","1.160"),("1.160","1.130","1.140"),
           ("1.190","1.150","1.180"),("1.180","1.140","1.150"),
           ("1.185","1.155","1.175"))
    h4=tuple(bar(Timeframe.H4,T-timedelta(hours=4*(len(trend)-1-i)),*x) for i,x in enumerate(trend))
    h1=tuple(bar(Timeframe.H1,T-timedelta(hours=len(trend)-1-i),*x) for i,x in enumerate(trend))
    m15=(bar(Timeframe.M15,T+timedelta(minutes=15),"1.191","1.179","1.185"),
         bar(Timeframe.M15,T+timedelta(minutes=30),"1.186","1.165","1.168"))
    return SimProtectionBars(h4,h1,m15),T+timedelta(minutes=30)


class SimPositionProtectionTests(unittest.TestCase):
    def test_p495_protection_role_requires_causal_matching_sim_position_and_never_exit(self):
        p=position()
        empty=observe_sim_protection_role("S3",None,T)
        self.assertFalse(empty.research_position_present)
        a=observe_sim_protection_role("S3",p,T)
        self.assertTrue(a.research_position_present)
        self.assertFalse(a.verified_real_position or a.may_auto_exit or a.may_open_position)
        self.assertEqual(a.action,"NO_SIGNAL")
        short=replace(p,side="SHORT",entry_price=D("1.200"),planned_target=D("1.100"))
        self.assertTrue(observe_sim_protection_role("FX-B10",short,T).research_position_present)
        with self.assertRaisesRegex(ValueError,"POSITION_SIDE"):
            observe_sim_protection_role("FX-B10",p,T)
        with self.assertRaisesRegex(ValueError,"POSITION_SIDE"):
            observe_sim_protection_role("S3",replace(p,known_at=T+timedelta(seconds=1)),T)
        with self.assertRaises(ValueError):
            replace(p,instrument="EURUSD")
        with self.assertRaises(TypeError):
            observe_sim_protection_role("S3",True,T)
        with self.assertRaises(ValueError):
            observe_sim_protection_role("B1",p,T)

    def test_p496_requires_exact_prior_h1_h4_and_closed_causal_m15_lineage(self):
        data,decision=fixture()
        self.assertEqual(validate_sim_protection_context(data,decision),T)
        with self.assertRaisesRegex(ValueError,"CUTOFF"):
            validate_sim_protection_context(replace(data,h1=data.h1[:-1]+(data.h1[-2],)),decision)
        with self.assertRaises(ValueError):
            validate_sim_protection_context(data,T+timedelta(minutes=15))
        b=data.h4[-1]
        late=replace(b,observation=replace(b.observation,retrieved_at_utc=T+timedelta(seconds=1)))
        with self.assertRaisesRegex(ValueError,"FUTURE"):
            validate_sim_protection_context(replace(data,h4=data.h4[:-1]+(late,)),decision)
        with self.assertRaises(ValueError):
            validate_sim_protection_context(replace(data,m15=list(data.m15)),decision)

    def test_p497_requires_dual_preknown_trends_and_never_uses_m15_to_reclassify(self):
        data,decision=fixture()
        pivot=SyntheticPivotParameters("SIM:PIVOT",1,1)
        a=observe_sim_protection_regime("S3",data,pivot,decision)
        self.assertEqual((a.h4.direction,a.h1.direction),("UP","UP"))
        self.assertTrue(all(p.known_at<=T for p in a.h4.pivots+a.h1.pivots))
        self.assertIsNone(observe_sim_protection_regime("FX-B10",data,pivot,decision))
        self.assertEqual(a,observe_sim_protection_regime("S3",replace(data,m15=data.m15[:1]),pivot,decision))
        flat=tuple(replace(b,high=D("1.200"),low=D("1.100")) for b in data.h1)
        self.assertIsNone(observe_sim_protection_regime("S3",replace(data,h1=flat),pivot,decision))

    def test_p498_only_prior_position_target_near_known_structure_with_watch_fallback(self):
        data,decision=fixture()
        pivot=SyntheticPivotParameters("SIM:PIVOT",1,1)
        levels=SimProtectionLevelPolicy("SIM:LEVEL",3,D("0.5"))
        p=replace(position(),planned_target=D("1.190"))
        a=observe_sim_protection_level("S3",data,pivot,decision,levels,p)
        self.assertEqual((a.structural_level,a.research_target),(D("1.190"),D("1.190")))
        self.assertTrue(a.role.research_position_present)
        watch=observe_sim_protection_level("S3",data,pivot,decision,levels,None)
        self.assertEqual(watch.structural_level,a.structural_level)
        self.assertFalse(watch.role.research_position_present)
        self.assertIsNone(observe_sim_protection_level("S3",data,pivot,decision,levels,
                          replace(p,planned_target=D("1.300"))))
        with self.assertRaisesRegex(ValueError,"PREDATE"):
            observe_sim_protection_level("S3",data,pivot,decision,levels,
                          replace(p,known_at=T+timedelta(seconds=1)))

    def test_p499_first_near_target_closed_approach_has_no_fill_assertion(self):
        data,decision=fixture()
        pivot=SyntheticPivotParameters("SIM:PIVOT",1,1)
        levels=SimProtectionLevelPolicy("SIM:LEVEL",3,D("0.5"))
        p=replace(position(),planned_target=D("1.190"))
        a=observe_sim_protection_approach("S3",data,pivot,decision,levels,p)
        self.assertEqual((a.index,a.extreme,a.micro_level,a.wick_fraction),
                         (0,D("1.191"),D("1.179"),D("0.5")))
        self.assertEqual(a,observe_sim_protection_approach("S3",replace(data,m15=data.m15[:1]),
                         pivot,decision,levels,p))
        self.assertEqual(a.level.role.action,"NO_SIGNAL")
        self.assertFalse(a.level.role.may_auto_exit)
        self.assertIsNone(observe_sim_protection_approach("S3",data,pivot,decision,
                          replace(levels,near_tr=D("0.01")),None))

    def test_p500_later_causal_micro_break_is_protective_not_reversal_entry(self):
        data,decision=fixture()
        pivot=SyntheticPivotParameters("SIM:PIVOT",1,1)
        levels=SimProtectionLevelPolicy("SIM:LEVEL",3,D("0.5"))
        p=replace(position(),planned_target=D("1.190"))
        a=observe_sim_protection_micro("S3",data,pivot,decision,levels,p)
        self.assertEqual((a.index,a.close),(1,D("1.168")))
        self.assertFalse(a.approach.level.role.may_open_position)
        self.assertIsNone(observe_sim_protection_micro("S3",replace(data,m15=data.m15[:1]),
                          pivot,decision,levels,p))
        b=replace(data.m15[1],high=D("1.200"))
        self.assertIsNone(observe_sim_protection_micro("S3",replace(data,m15=(data.m15[0],b)),
                          pivot,decision,levels,p))

    def test_p501_uses_exit_bid_not_ask_and_never_asserts_actual_fill(self):
        data,decision=fixture()
        pivot=SyntheticPivotParameters("SIM:PIVOT",1,1)
        levels=SimProtectionLevelPolicy("SIM:LEVEL",3,D("0.5"))
        qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
        p=replace(position(),planned_target=D("1.190"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.1899"),D("1.1901"),QuoteQuality.VERIFIED)
        a=observe_sim_protection_quote("S3",data,pivot,decision,levels,p,qp,q)
        self.assertEqual((a.exit_side,a.indicative_exit_price),("BID",q.bid))
        self.assertFalse(a.target_reached_by_quote or a.actual_fill_verified)
        b=observe_sim_protection_quote("S3",data,pivot,decision,levels,p,qp,
                                      replace(q,bid=D("1.190")))
        self.assertTrue(b.target_reached_by_quote)
        self.assertFalse(b.actual_fill_verified)
        self.assertIsNone(observe_sim_protection_quote("S3",data,pivot,decision,levels,p,qp,
                          replace(q,ask=D("1.210"))))
        with self.assertRaises(ValueError):
            observe_sim_protection_quote("S3",data,pivot,decision,levels,p,qp,replace(q,provider="LIVE"))

    def test_p502_only_matching_sim_position_can_have_protective_hypothesis(self):
        data,decision=fixture()
        pivot=SyntheticPivotParameters("SIM:PIVOT",1,1)
        levels=SimProtectionLevelPolicy("SIM:LEVEL",3,D("0.5"))
        qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
        p=replace(position(),planned_target=D("1.190"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.168"),D("1.1682"),QuoteQuality.VERIFIED)
        a=observe_sim_protection_warning("S3",data,pivot,decision,levels,p,qp,q)
        self.assertTrue(a.research_protective_warning)
        self.assertFalse(a.watch_only)
        self.assertFalse(any((a.may_publish,a.may_auto_exit,a.may_open_position,a.actual_fill_verified)))
        self.assertEqual(a.action,"NO_SIGNAL")
        b=observe_sim_protection_warning("S3",data,pivot,decision,levels,None,qp,q)
        self.assertTrue(b.watch_only)
        self.assertFalse(b.research_protective_warning)
        early=T+timedelta(minutes=15)
        stale=replace(q,event_time_utc=early,first_known_utc=early)
        self.assertFalse(observe_sim_protection_warning("S3",data,pivot,decision,levels,p,qp,stale).research_protective_warning)

    def test_p503_sealed_receipt_rebuild_rejects_forged_actual_position_and_exit(self):
        data,decision=fixture()
        pivot=SyntheticPivotParameters("SIM:PIVOT",1,1)
        levels=SimProtectionLevelPolicy("SIM:LEVEL",3,D("0.5"))
        qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
        p=replace(position(),planned_target=D("1.190"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.168"),D("1.1682"),QuoteQuality.VERIFIED)
        a=compute_sim_protection_receipt("S3",data,pivot,decision,levels,p,qp,q)
        self.assertEqual(a.original_anchors,(127,137))
        self.assertFalse(a.actual_position_verified or a.release_ready or a.source_numeric_approved)
        self.assertEqual(a,verify_sim_protection_receipt(a,"S3",data,pivot,decision,levels,p,qp,q))
        for bad in (replace(a,actual_position_verified=True),replace(a,original_anchors=None),
                    replace(a,warning=replace(a.warning,may_auto_exit=True)),replace(a,action="SELL")):
            with self.assertRaisesRegex(ValueError,"RECEIPT_DRIFT"):
                verify_sim_protection_receipt(bad,"S3",data,pivot,decision,levels,p,qp,q)

    def test_p504_reflected_protection_changes_exit_side_not_real_authority(self):
        data,decision=fixture()
        pivot=SyntheticPivotParameters("SIM:PIVOT",1,1)
        levels=SimProtectionLevelPolicy("SIM:LEVEL",3,D("0.5"))
        qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
        p=replace(position(),planned_target=D("1.190"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.168"),D("1.1682"),QuoteQuality.VERIFIED)
        a=compute_paired_sim_protection(data,pivot,decision,levels,p,None,qp,q)
        k=D("2.300")
        def mirror(b):
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        rd=SimProtectionBars(*(tuple(map(mirror,rows)) for rows in (data.h4,data.h1,data.m15)))
        short=replace(p,side="SHORT",entry_price=k-p.entry_price,planned_target=k-p.planned_target)
        qr=replace(q,bid=k-q.ask,ask=k-q.bid)
        b=compute_paired_sim_protection(rd,pivot,decision,levels,None,short,qp,qr)
        self.assertTrue(a.long.warning.research_protective_warning and b.short.warning.research_protective_warning)
        self.assertEqual((a.long.warning.observed_quote.exit_side,b.short.warning.observed_quote.exit_side),("BID","ASK"))
        self.assertIsNone(b.short.original_anchors)
        self.assertFalse(a.numeric_mirror_authorized or b.short.actual_position_verified)
        self.assertEqual(a,verify_paired_sim_protection(a,data,pivot,decision,levels,p,None,qp,q))
        with self.assertRaisesRegex(ValueError,"PAIRED_PROTECTION_DRIFT"):
            verify_paired_sim_protection(replace(a,long=a.short),data,pivot,decision,levels,p,None,qp,q)

    def test_p505_replay_requires_expanding_causal_windows_and_never_claims_fill(self):
        data,decision=fixture()
        pivot=SyntheticPivotParameters("SIM:PIVOT",1,1)
        levels=SimProtectionLevelPolicy("SIM:LEVEL",3,D("0.5"))
        qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
        p=replace(position(),planned_target=D("1.190"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.168"),D("1.1682"),QuoteQuality.VERIFIED)
        early=T+timedelta(minutes=15)
        w0=ProtectionReplayWindow(replace(data,m15=data.m15[:1]),early,
                                   replace(q,event_time_utc=early,first_known_utc=early))
        w1=ProtectionReplayWindow(data,decision,q)
        a,b=replay_sim_protection((w0,w1),pivot,levels,p,None,qp)
        self.assertFalse(a.long.warning.research_protective_warning)
        self.assertTrue(b.long.warning.research_protective_warning)
        self.assertEqual(a.long.warning.observed_quote.approach,b.long.warning.observed_quote.approach)
        self.assertFalse(b.long.warning.actual_fill_verified)
        later=decision+timedelta(seconds=1)
        with self.assertRaisesRegex(ValueError,"RETROACTIVE"):
            replay_sim_protection((replace(w0,decision=decision),replace(w1,decision=later,
                 quote=replace(q,event_time_utc=later,first_known_utc=later))),pivot,levels,p,None,qp)
