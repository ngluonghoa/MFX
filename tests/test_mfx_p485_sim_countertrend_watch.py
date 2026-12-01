"""SIM-only B7/FX-S11 watch role and causal data fixtures."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from decimal import Decimal
from forex_trading.quotes import Quote,QuoteQuality
import unittest

from forex_trading.market_data import (
    BarCoverage,BarLifecycle,BarSide,MarketBar,MarketBarKey,
    Observation,SourceQuality,Timeframe,
)
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p471_sim_major_reversal_research import MajorReversalBars,MajorReversalPolicy
from mfx_research.p485_sim_countertrend_watch import CountertrendWatchPolicy,validate_countertrend_inputs,observe_countertrend_regime,CountertrendLevelPolicy,observe_countertrend_level,observe_countertrend_reaction,observe_countertrend_reclaim,CountertrendQuotePolicy,observe_countertrend_quality,observe_countertrend_receipt,rebuild_countertrend_receipt,compute_paired_countertrend_watch,verify_paired_countertrend_watch,CountertrendReplayWindow,replay_countertrend_watch

D=Decimal
T=datetime(2026,11,10,0,tzinfo=timezone.utc)


def bar(tf,end,high,low,close):
    span={Timeframe.D1:timedelta(days=1),Timeframe.H4:timedelta(hours=4),
          Timeframe.H1:timedelta(hours=1),Timeframe.M15:timedelta(minutes=15)}[tf]
    key=MarketBarKey("SIM:EURUSD",tf,end-span,end,"SIM:UTC-CLOSED","SIM:AGG",BarSide.MID)
    obs=Observation("SIM:OFFLINE","SIM:"+tf.value,"SIM:IN_MEMORY","SIM:REV1",
                    "f"*64,end,end,"SIM:UTC","SYNTHETIC_ONLY")
    return MarketBar(key,obs,1,end,D(close),D(high),D(low),D(close),
                     BarLifecycle.CLOSED,BarCoverage.COMPLETE,SourceQuality.VERIFIED)


def fixture():
    trend=(("1.220","1.190","1.210"),("1.230","1.200","1.220"),
           ("1.215","1.180","1.190"),("1.220","1.190","1.205"),
           ("1.205","1.170","1.180"),("1.210","1.180","1.200"),
           ("1.200","1.175","1.185"))
    d=tuple(bar(Timeframe.D1,T-timedelta(days=len(trend)-1-i),*x) for i,x in enumerate(trend))
    h4=tuple(bar(Timeframe.H4,T-timedelta(hours=4*(len(trend)-1-i)),*x) for i,x in enumerate(trend))
    h1=tuple(bar(Timeframe.H1,T-timedelta(hours=3-i),"1.194","1.175","1.185") for i in range(4))
    m15=(bar(Timeframe.M15,T+timedelta(minutes=15),"1.180","1.168","1.171"),
         bar(Timeframe.M15,T+timedelta(minutes=30),"1.190","1.170","1.184"))
    p=MajorReversalPolicy("SIM:CT",SyntheticPivotParameters("SIM:PIVOT",1,1),7,3,96,8)
    return MajorReversalBars(d,h4,h1,m15,(),()),CountertrendWatchPolicy("SIM:WATCH",p),T+timedelta(minutes=30)


class CountertrendWatchTests(unittest.TestCase):
    def test_p485_countertrend_labels_are_watch_only_and_reject_entry_confirmation_windows(self):
        data,p,decision=fixture()
        for label in ("B7","FX-S11"):
            self.assertEqual(validate_countertrend_inputs(label,data,p,decision),T)
        for label in ("B1","FX-B10","S1"):
            with self.assertRaisesRegex(ValueError,"ONLY_COUNTERTREND"):
                validate_countertrend_inputs(label,data,p,decision)
        later=bar(Timeframe.H4,T+timedelta(hours=4),"1.200","1.170","1.190")
        with self.assertRaisesRegex(ValueError,"NO_ENTRY_CONFIRMATION"):
            validate_countertrend_inputs("B7",replace(data,confirm_h4=(later,)),p,T+timedelta(hours=4))
        with self.assertRaises(TypeError):
            validate_countertrend_inputs("B7",data,p.structure,decision)

    def test_p486_requires_both_prior_regimes_and_rejects_opposite_label(self):
        data,p,decision=fixture()
        receipt=observe_countertrend_regime("B7",data,p,decision)
        self.assertIsNotNone(receipt)
        self.assertEqual((receipt.daily.direction,receipt.four_hour.direction,receipt.cutoff),
                         ("DOWN","DOWN",T))
        self.assertTrue(receipt.watch_only)
        self.assertIsNone(observe_countertrend_regime("FX-S11",data,p,decision))
        flat=tuple(replace(b,high=D("1.220"),low=D("1.160")) for b in data.h4)
        self.assertIsNone(observe_countertrend_regime("B7",replace(data,h4=flat),p,decision))
        self.assertTrue(all(x.known_at<=T for x in receipt.daily.pivots+receipt.four_hour.pivots))

    def test_p487_uses_preknown_h4_level_and_prior_h1_tr_not_trigger_bars(self):
        data,p,decision=fixture()
        levels=CountertrendLevelPolicy("SIM:LEVEL",D("0.5"),D("0.5"))
        receipt=observe_countertrend_level("B7",data,p,decision,levels)
        self.assertIsNotNone(receipt)
        self.assertEqual(receipt.level,D("1.170"))
        self.assertEqual(receipt.prior_close,D("1.185"))
        self.assertEqual(receipt.mean_tr,D("0.019"))
        self.assertEqual(receipt.extension,D("0.015"))
        self.assertIsNone(observe_countertrend_level("B7",data,p,decision,
                          replace(levels,min_extension_tr=D("1"))))
        changed=replace(data,m15=data.m15[:1])
        self.assertEqual(receipt,observe_countertrend_level("B7",changed,p,decision,levels))

    def test_p488_first_closed_reaction_is_bounded_and_breach_is_not_a_watch(self):
        data,p,decision=fixture()
        levels=CountertrendLevelPolicy("SIM:LEVEL",D("0.5"),D("0.5"))
        reaction=observe_countertrend_reaction("B7",data,p,decision,levels)
        self.assertEqual((reaction.index,reaction.extreme,reaction.micro_level),
                         (0,D("1.168"),D("1.180")))
        self.assertEqual(reaction.known_at,T+timedelta(minutes=15))
        self.assertEqual(reaction,observe_countertrend_reaction("B7",
                         replace(data,m15=data.m15[:1]),p,decision,levels))
        breach=replace(data.m15[0],low=D("1.150"))
        self.assertIsNone(observe_countertrend_reaction("B7",replace(data,m15=(breach,)+data.m15[1:]),
                          p,decision,levels))

    def test_p489_reclaim_is_later_closed_causal_and_not_entry(self):
        data,p,decision=fixture()
        levels=CountertrendLevelPolicy("SIM:LEVEL",D("0.5"),D("0.5"))
        result=observe_countertrend_reclaim("B7",data,p,decision,levels)
        self.assertEqual((result.index,result.close),(1,D("1.184")))
        self.assertTrue(result.watch_only)
        self.assertIsNone(observe_countertrend_reclaim("B7",replace(data,m15=data.m15[:1]),
                          p,decision,levels))
        broken=replace(data.m15[1],low=D("1.160"))
        self.assertIsNone(observe_countertrend_reclaim("B7",replace(data,m15=(data.m15[0],broken)),
                          p,decision,levels))

    def test_p490_requires_verified_causal_sim_quote_and_bounded_spread(self):
        data,p,decision=fixture()
        levels=CountertrendLevelPolicy("SIM:LEVEL",D("0.5"),D("0.5"))
        qp=CountertrendQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.184"),D("1.1842"),QuoteQuality.VERIFIED)
        result=observe_countertrend_quality("B7",data,p,decision,levels,qp,q)
        self.assertEqual(result.spread,D("0.0002"))
        self.assertTrue(result.watch_only)
        self.assertIsNone(observe_countertrend_quality("B7",data,p,decision,levels,qp,
                          replace(q,ask=D("1.190"))))
        stale=replace(q,event_time_utc=decision-timedelta(minutes=2),first_known_utc=decision)
        self.assertIsNone(observe_countertrend_quality("B7",data,p,decision,levels,qp,stale))
        with self.assertRaises(ValueError):
            observe_countertrend_quality("B7",data,p,decision,levels,qp,replace(q,provider="LIVE"))

    def test_p491_receipt_binds_original_and_overlay_without_any_action_authority(self):
        data,p,decision=fixture()
        levels=CountertrendLevelPolicy("SIM:LEVEL",D("0.5"),D("0.5"))
        qp=CountertrendQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.184"),D("1.1842"),QuoteQuality.VERIFIED)
        a=observe_countertrend_receipt("B7",data,p,decision,levels,qp,q)
        b=observe_countertrend_receipt("FX-S11",data,p,decision,levels,qp,q)
        self.assertEqual(a.original_anchors,(83,93))
        self.assertIsNone(b.original_anchors)
        self.assertEqual(a.input_sha256,b.input_sha256)
        self.assertIsNotNone(a.quality)
        self.assertIsNone(b.quality)
        for row in (a,b):
            self.assertEqual(row.action,"NO_SIGNAL")
            self.assertTrue(row.watch_only)
            self.assertFalse(any((row.source_numeric_approved,row.may_open_position,
                                 row.may_auto_exit,row.may_publish,row.release_ready)))

    def test_p492_exact_rebuild_rejects_forged_watch_authority_and_provenance(self):
        data,p,decision=fixture()
        levels=CountertrendLevelPolicy("SIM:LEVEL",D("0.5"),D("0.5"))
        qp=CountertrendQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.184"),D("1.1842"),QuoteQuality.VERIFIED)
        row=observe_countertrend_receipt("B7",data,p,decision,levels,qp,q)
        self.assertEqual(row,rebuild_countertrend_receipt(row,"B7",data,p,decision,levels,qp,q))
        for forged in (replace(row,may_open_position=True),replace(row,action="BUY"),
                       replace(row,watch_only=1),replace(row,original_anchors=None)):
            with self.assertRaisesRegex(ValueError,"RECEIPT_DRIFT"):
                rebuild_countertrend_receipt(forged,"B7",data,p,decision,levels,qp,q)

    def test_p493_reflection_preserves_watch_geometry_not_original_approval(self):
        data,p,decision=fixture()
        levels=CountertrendLevelPolicy("SIM:LEVEL",D("0.5"),D("0.5"))
        qp=CountertrendQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.184"),D("1.1842"),QuoteQuality.VERIFIED)
        a=compute_paired_countertrend_watch(data,p,decision,levels,qp,q)
        k=D("2.300")
        def mirror(b):
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        rd=MajorReversalBars(*(tuple(map(mirror,rows)) for rows in
                         (data.d1,data.h4,data.h1,data.m15,data.confirm_h4,data.confirm_d1)))
        qr=replace(q,bid=k-q.ask,ask=k-q.bid)
        b=compute_paired_countertrend_watch(rd,p,decision,levels,qp,qr)
        self.assertEqual(a.long_watch.quality.spread,b.short_watch.quality.spread)
        self.assertEqual(a.long_watch.reaction.extreme+k-b.short_watch.reaction.extreme,
                         2*a.long_watch.reaction.extreme)
        self.assertEqual(a.long_watch.level.extension,b.short_watch.level.extension)
        self.assertIsNone(b.short_watch.original_anchors)
        self.assertFalse(a.conflict or b.conflict or a.numeric_mirror_authorized or b.may_open_position)
        self.assertEqual(a,verify_paired_countertrend_watch(a,data,p,decision,levels,qp,q))
        with self.assertRaisesRegex(ValueError,"PAIRED_WATCH_DRIFT"):
            verify_paired_countertrend_watch(replace(a,long_watch=a.short_watch),data,p,decision,levels,qp,q)

    def test_p494_replay_preserves_first_reaction_and_denies_retroactive_admission(self):
        data,p,decision=fixture()
        levels=CountertrendLevelPolicy("SIM:LEVEL",D("0.5"),D("0.5"))
        qp=CountertrendQuotePolicy("SIM:QUOTE",timedelta(minutes=1),D("0.1"))
        early=T+timedelta(minutes=15)
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.184"),D("1.1842"),QuoteQuality.VERIFIED)
        w0=CountertrendReplayWindow(replace(data,m15=data.m15[:1]),early,
                         replace(q,event_time_utc=early,first_known_utc=early))
        w1=CountertrendReplayWindow(data,decision,q)
        a,b=replay_countertrend_watch((w0,w1),p,levels,qp)
        self.assertEqual(a.long_watch.reaction,b.long_watch.reaction)
        self.assertIsNone(a.long_watch.quality)
        self.assertIsNotNone(b.long_watch.quality)
        self.assertEqual(b.action,"NO_SIGNAL")
        late=replace(w0,decision=decision)
        with self.assertRaisesRegex(ValueError,"DECISION_ORDER"):
            replay_countertrend_watch((late,w1),p,levels,qp)
        after=decision+timedelta(seconds=1)
        with self.assertRaisesRegex(ValueError,"RETROACTIVE"):
            replay_countertrend_watch((late,replace(w1,decision=after,
                   quote=replace(q,event_time_utc=after,first_known_utc=after))),p,levels,qp)
