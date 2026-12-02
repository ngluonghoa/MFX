"""Hermetic S8/FX-B11 exhaustion role and simulated position regressions."""
from dataclasses import replace
from datetime import datetime,timedelta,timezone
from decimal import Decimal
import unittest
from forex_trading.market_data import (BarCoverage,BarLifecycle,BarSide,MarketBar,MarketBarKey,Observation,SourceQuality,Timeframe)
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p471_sim_major_reversal_research import MajorReversalBars,MajorReversalPolicy

from mfx_research.p495_sim_position_protection import SimOpenProtectionPosition
from mfx_research.p506_sim_exhaustion_protection import observe_sim_exhaustion_role,SimExhaustionBars,validate_sim_exhaustion_context,SimExhaustionPolicy,observe_sim_exhaustion_regime,observe_sim_exhaustion_reaction

D=Decimal
T=datetime(2026,11,10,0,tzinfo=timezone.utc)


def bar(tf,end,high,low,close):
    span={Timeframe.D1:timedelta(days=1),Timeframe.H4:timedelta(hours=4),
          Timeframe.H1:timedelta(hours=1),Timeframe.M15:timedelta(minutes=15)}[tf]
    key=MarketBarKey("SIM:EURUSD",tf,end-span,end,"SIM:UTC-CLOSED","SIM:AGG",BarSide.MID)
    obs=Observation("SIM:OFFLINE","SIM:"+tf.value,"SIM:IN_MEMORY","SIM:REV1","f"*64,end,end,"SIM:UTC","SYNTHETIC_ONLY")
    return MarketBar(key,obs,1,end,D(close),D(high),D(low),D(close),
                     BarLifecycle.CLOSED,BarCoverage.COMPLETE,SourceQuality.VERIFIED)


def fixture():
    values=tuple((D("1.120")+D("0.010")*i) for i in range(6))+(D("1.200"),)
    daily=tuple(bar(Timeframe.D1,T-timedelta(days=len(values)-1-i),c+D("0.010"),c-D("0.010"),c)
                for i,c in enumerate(values))
    h4=tuple(bar(Timeframe.H4,T-timedelta(hours=4*(len(values)-1-i)),c+D("0.010"),c-D("0.010"),c)
             for i,c in enumerate(values))
    h1=tuple(bar(Timeframe.H1,T-timedelta(hours=3-i),"1.210","1.190","1.200") for i in range(4))
    m15=(bar(Timeframe.M15,T+timedelta(minutes=15),"1.215","1.195","1.202"),
         bar(Timeframe.M15,T+timedelta(minutes=30),"1.204","1.185","1.190"))
    c4=(bar(Timeframe.H4,T+timedelta(hours=4),"1.210","1.195","1.200"),
        bar(Timeframe.H4,T+timedelta(hours=8),"1.201","1.180","1.190"))
    c1=(bar(Timeframe.H1,T+timedelta(hours=1),"1.210","1.195","1.200"),
        bar(Timeframe.H1,T+timedelta(hours=2),"1.201","1.180","1.190"))
    p=MajorReversalPolicy("SIM:EXHAUST",SyntheticPivotParameters("SIM:PIVOT",1,1),7,3,96,8)
    return SimExhaustionBars(MajorReversalBars(daily,h4,h1,m15,c4,()),c1),p,T+timedelta(hours=8)


class SimExhaustionProtectionTests(unittest.TestCase):
    def test_p506_exhaustion_role_never_enters_or_exits_actual_positions(self):
        p=SimOpenProtectionPosition("SIM:EXHAUST","SIM:EURUSD","LONG",T,T,D("1.100"),D("1.200"))
        a=observe_sim_exhaustion_role("S8",p,T)
        self.assertTrue(a.research_position_present)
        self.assertFalse(a.may_open_position or a.may_auto_exit or a.verified_real_position)
        self.assertEqual(a.action,"NO_SIGNAL")
        self.assertFalse(observe_sim_exhaustion_role("S8",None,T).research_position_present)
        short=replace(p,side="SHORT",entry_price=D("1.200"),planned_target=D("1.100"))
        self.assertTrue(observe_sim_exhaustion_role("FX-B11",short,T).research_position_present)
        with self.assertRaisesRegex(ValueError,"POSITION_SIDE"):
            observe_sim_exhaustion_role("FX-B11",p,T)
        with self.assertRaisesRegex(ValueError,"POSITION_SIDE"):
            observe_sim_exhaustion_role("S8",replace(p,known_at=T+timedelta(seconds=1)),T)
        with self.assertRaisesRegex(ValueError,"ONLY_EXHAUSTION"):
            observe_sim_exhaustion_role("S3",p,T)
        with self.assertRaises(TypeError):
            observe_sim_exhaustion_role("S8",True,T)

    def test_p507_closed_causal_prior_and_later_confirmation_windows_remain_synthetic(self):
        data,p,decision=fixture()
        self.assertEqual(validate_sim_exhaustion_context(data,p,decision),T)
        with self.assertRaises(ValueError):
            validate_sim_exhaustion_context(data,p,T+timedelta(hours=2))
        with self.assertRaises(ValueError):
            validate_sim_exhaustion_context(replace(data,confirm_h1=data.confirm_h1[1:]),p,decision)
        with self.assertRaisesRegex(ValueError,"BOUNDED"):
            validate_sim_exhaustion_context(replace(data,confirm_h1=list(data.confirm_h1)),p,decision)
        bad=replace(data.major.h1[-1],observation=replace(data.major.h1[-1].observation,
                    retrieved_at_utc=T+timedelta(seconds=1)))
        with self.assertRaisesRegex(ValueError,"FUTURE"):
            validate_sim_exhaustion_context(replace(data,major=replace(data.major,h1=data.major.h1[:-1]+(bad,))),p,decision)

    def test_p508_acceleration_uses_excluded_prior_return_and_tr_baseline_on_both_frames(self):
        data,p,decision=fixture()
        limits=SimExhaustionPolicy("SIM:LIMIT",D("2.5"),D("1.2"),D("0.5"),D("1"))
        a=observe_sim_exhaustion_regime("S8",data,p,decision,limits,None)
        self.assertEqual(a.d1.directional_move,D("0.030"))
        self.assertEqual(a.d1.prior_mean_move,D("0.010"))
        self.assertEqual(a.h4.prior_mean_move,D("0.010"))
        self.assertEqual(a.d1.known_at,T)
        self.assertIsNone(observe_sim_exhaustion_regime("FX-B11",data,p,decision,limits,None))
        b=replace(data.major.h4[-1],close=D("1.190"))
        altered=replace(data,major=replace(data.major,h4=data.major.h4[:-1]+(b,)))
        self.assertIsNone(observe_sim_exhaustion_regime("S8",altered,p,decision,limits,None))
        self.assertIsNone(observe_sim_exhaustion_regime("S8",data,p,decision,
                          replace(limits,min_return_multiple=D("4")),None))

    def test_p509_bounded_closed_failed_extension_uses_wick_not_volume_or_major_top(self):
        data,p,decision=fixture()
        limits=SimExhaustionPolicy("SIM:LIMIT",D("2.5"),D("1.2"),D("0.5"),D("1"))
        a=observe_sim_exhaustion_reaction("S8",data,p,decision,limits,None)
        self.assertEqual((a.index,a.extreme,a.micro,a.wick_fraction),
                         (0,D("1.215"),D("1.195"),D("0.65")))
        self.assertFalse(a.regime.role.research_position_present)
        self.assertEqual(a.regime.role.action,"NO_SIGNAL")
        self.assertIsNone(observe_sim_exhaustion_reaction("S8",data,p,decision,
                          replace(limits,min_wick_fraction=D("0.9")),None))
        self.assertIsNone(observe_sim_exhaustion_reaction("S8",data,p,decision,
                          replace(limits,max_extension_tr=D("0.1")),None))

    def test_p510_first_causal_micro_reversal_requires_closed_cross_and_no_new_extreme(self):
        from mfx_research.p506_sim_exhaustion_protection import observe_sim_exhaustion_micro
        data,p,decision=fixture()
        limits=SimExhaustionPolicy("SIM:LIMIT",D("2.5"),D("1.2"),D("0.5"),D("1"))
        a=observe_sim_exhaustion_micro("S8",data,p,decision,limits,None)
        self.assertEqual((a.index,a.close,a.known_at),(1,D("1.190"),T+timedelta(minutes=30)))
        broken=replace(data.major.m15[1],high=D("1.216"))
        self.assertIsNone(observe_sim_exhaustion_micro("S8",replace(data,major=replace(data.major,
                          m15=(data.major.m15[0],broken))),p,decision,limits,None))
        late=replace(data.major.m15[0],observation=replace(data.major.m15[0].observation,
                     retrieved_at_utc=T+timedelta(minutes=16)))
        self.assertIsNone(observe_sim_exhaustion_micro("S8",replace(data,major=replace(data.major,
                          m15=(late,data.major.m15[1]))),p,decision,limits,None))

    def test_p511_later_dual_frame_confirmation_requires_independent_closed_recovery(self):
        from mfx_research.p506_sim_exhaustion_protection import observe_sim_exhaustion_confirmation
        data,p,decision=fixture()
        limits=SimExhaustionPolicy("SIM:LIMIT",D("2.5"),D("1.2"),D("0.5"),D("1"))
        a=observe_sim_exhaustion_confirmation("S8",data,p,decision,limits,None)
        self.assertEqual((a.h1_index,a.h4_index,a.known_at),(1,1,decision))
        for altered in (replace(data,confirm_h1=data.confirm_h1[:1]),
                        replace(data,major=replace(data.major,confirm_h4=data.major.confirm_h4[:1]))):
            self.assertIsNone(observe_sim_exhaustion_confirmation("S8",altered,p,decision,limits,None))
        b=replace(data.confirm_h1[0],high=D("1.220"))
        self.assertIsNone(observe_sim_exhaustion_confirmation("S8",replace(data,confirm_h1=(b,data.confirm_h1[1])),
                          p,decision,limits,None))

    def test_p512_causal_exit_side_quote_never_claims_fill_and_rejects_bad_spread(self):
        from forex_trading.quotes import Quote,QuoteQuality
        from mfx_research.p495_sim_position_protection import SimProtectionQuotePolicy
        from mfx_research.p506_sim_exhaustion_protection import observe_sim_exhaustion_quote
        data,p,decision=fixture()
        limits=SimExhaustionPolicy("SIM:LIMIT",D("2.5"),D("1.2"),D("0.5"),D("1"))
        qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=2),D("0.1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.190"),D("1.1902"),QuoteQuality.VERIFIED)
        a=observe_sim_exhaustion_quote("S8",data,p,decision,limits,None,qp,q)
        self.assertEqual((a.exit_side,a.indicative_price,a.actual_fill_verified),("BID",D("1.190"),False))
        for bad in (replace(q,ask=D("1.200")),replace(q,quality=QuoteQuality.UNVERIFIED),
                    replace(q,event_time_utc=decision-timedelta(seconds=1))):
            self.assertIsNone(observe_sim_exhaustion_quote("S8",data,p,decision,limits,None,qp,bad))
        with self.assertRaisesRegex(ValueError,"FUTURE_QUOTE"):
            observe_sim_exhaustion_quote("S8",data,p,decision,limits,None,qp,
                                         replace(q,first_known_utc=decision+timedelta(seconds=1)))

    def test_p513_only_causal_matching_sim_position_can_receive_exhaustion_warning(self):
        from forex_trading.quotes import Quote,QuoteQuality
        from mfx_research.p495_sim_position_protection import SimProtectionQuotePolicy
        from mfx_research.p506_sim_exhaustion_protection import observe_sim_exhaustion_warning
        data,p,decision=fixture()
        limits=SimExhaustionPolicy("SIM:LIMIT",D("2.5"),D("1.2"),D("0.5"),D("1"))
        qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=2),D("0.1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.190"),D("1.1902"),QuoteQuality.VERIFIED)
        pos=SimOpenProtectionPosition("SIM:POS","SIM:EURUSD","LONG",T,T,D("1.100"),D("1.220"))
        a=observe_sim_exhaustion_warning("S8",data,p,decision,limits,pos,qp,q)
        self.assertTrue(a.research_protective_warning)
        self.assertFalse(a.watch_only or a.may_open_position or a.may_auto_exit or a.actual_fill_verified or a.may_publish)
        self.assertEqual(a.action,"NO_SIGNAL")
        b=observe_sim_exhaustion_warning("S8",data,p,decision,limits,None,qp,q)
        self.assertTrue(b.watch_only)
        self.assertFalse(b.research_protective_warning)
        self.assertFalse(observe_sim_exhaustion_warning("S8",data,p,decision,limits,pos,qp,
                         replace(q,quality=QuoteQuality.UNVERIFIED)).research_protective_warning)

    def test_p514_sealed_original_and_overlay_receipts_reject_forged_release_authority(self):
        from forex_trading.quotes import Quote,QuoteQuality
        from mfx_research.p495_sim_position_protection import SimProtectionQuotePolicy
        from mfx_research.p506_sim_exhaustion_protection import compute_sim_exhaustion_receipt,verify_sim_exhaustion_receipt
        data,p,decision=fixture()
        limits=SimExhaustionPolicy("SIM:LIMIT",D("2.5"),D("1.2"),D("0.5"),D("1"))
        qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=2),D("0.1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.190"),D("1.1902"),QuoteQuality.VERIFIED)
        args=("S8",data,p,decision,limits,None,qp,q)
        a=compute_sim_exhaustion_receipt(*args)
        self.assertEqual(a.original_anchors,(182,192))
        self.assertEqual(len(a.input_sha256),64)
        self.assertEqual(verify_sim_exhaustion_receipt(a,*args),a)
        self.assertIsNone(compute_sim_exhaustion_receipt("FX-B11",*args[1:]).original_anchors)
        for bad in (replace(a,release_ready=True),replace(a,actual_position_verified=True),
                    replace(a,source_numeric_approved=True),replace(a,warning=replace(a.warning,may_auto_exit=True))):
            with self.assertRaisesRegex(ValueError,"RECEIPT_DRIFT"):
                verify_sim_exhaustion_receipt(bad,*args)

    def test_p515_reflected_exhaustion_is_short_protection_not_long_entry_or_numeric_mirror(self):
        from forex_trading.quotes import Quote,QuoteQuality
        from mfx_research.p495_sim_position_protection import SimProtectionQuotePolicy
        from mfx_research.p506_sim_exhaustion_protection import compute_paired_sim_exhaustion,verify_paired_sim_exhaustion
        data,p,decision=fixture()
        limits=SimExhaustionPolicy("SIM:LIMIT",D("2.5"),D("1.2"),D("0.5"),D("1"))
        qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=2),D("0.1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.190"),D("1.1902"),QuoteQuality.VERIFIED)
        pos=SimOpenProtectionPosition("SIM:LONG","SIM:EURUSD","LONG",T,T,D("1.100"),D("1.220"))
        short=SimOpenProtectionPosition("SIM:SHORT","SIM:EURUSD","SHORT",T,T,D("1.300"),D("1.180"))
        args=(data,p,decision,limits,pos,short,qp,q)
        a=compute_paired_sim_exhaustion(*args)
        self.assertTrue(a.long.warning.research_protective_warning)
        self.assertFalse(a.short.warning.research_protective_warning or a.numeric_mirror_authorized)
        def reflect(rows):
            return tuple(replace(b,open=D("2.4")-b.open,high=D("2.4")-b.low,
                                 low=D("2.4")-b.high,close=D("2.4")-b.close) for b in rows)
        major=data.major
        rd=SimExhaustionBars(replace(major,d1=reflect(major.d1),h4=reflect(major.h4),
                           h1=reflect(major.h1),m15=reflect(major.m15),
                           confirm_h4=reflect(major.confirm_h4)),reflect(data.confirm_h1))
        rq=replace(q,bid=D("2.4")-q.ask,ask=D("2.4")-q.bid)
        b=compute_paired_sim_exhaustion(rd,p,decision,limits,pos,short,qp,rq)
        self.assertFalse(b.long.warning.research_protective_warning)
        self.assertTrue(b.short.warning.research_protective_warning)
        self.assertEqual(b.short.warning.observed_quote.exit_side,"ASK")
        self.assertIsNone(b.short.original_anchors)
        self.assertFalse(b.short.warning.may_open_position or b.short.warning.may_auto_exit)
        self.assertEqual(verify_paired_sim_exhaustion(a,*args),a)
        with self.assertRaisesRegex(ValueError,"PAIRED_EXHAUSTION_DRIFT"):
            verify_paired_sim_exhaustion(replace(a,numeric_mirror_authorized=True),*args)

    def test_p516_exhaustion_replay_requires_immutable_and_causally_expanding_closed_evidence(self):
        from forex_trading.quotes import Quote,QuoteQuality
        from mfx_research.p495_sim_position_protection import SimProtectionQuotePolicy
        from mfx_research.p506_sim_exhaustion_protection import ExhaustionReplayWindow,replay_sim_exhaustion
        data,p,decision=fixture()
        limits=SimExhaustionPolicy("SIM:LIMIT",D("2.5"),D("1.2"),D("0.5"),D("1"))
        qp=SimProtectionQuotePolicy("SIM:QUOTE",timedelta(minutes=2),D("0.1"))
        q=Quote("SIM:OFFLINE","SIM:REV1",decision,decision,D("1.190"),D("1.1902"),QuoteQuality.VERIFIED)
        pos=SimOpenProtectionPosition("SIM:LONG","SIM:EURUSD","LONG",T,T,D("1.100"),D("1.220"))
        early=T+timedelta(minutes=15)
        first=ExhaustionReplayWindow(SimExhaustionBars(replace(data.major,m15=data.major.m15[:1],
                            confirm_h4=()),()),early,replace(q,event_time_utc=early,first_known_utc=early))
        last=ExhaustionReplayWindow(data,decision,q)
        a=replay_sim_exhaustion((first,last),p,limits,pos,None,qp)
        self.assertFalse(a[0].long.warning.research_protective_warning)
        self.assertTrue(a[1].long.warning.research_protective_warning)
        self.assertFalse(a[1].long.warning.may_auto_exit)
        with self.assertRaisesRegex(ValueError,"DECISION_ORDER"):
            replay_sim_exhaustion((last,first),p,limits,pos,None,qp)
        changed=replace(data.major.m15[0],close=D("1.201"))
        bad=replace(last,data=replace(data,major=replace(data.major,m15=(changed,data.major.m15[1]))))
        with self.assertRaisesRegex(ValueError,"PREFIX_REWRITE"):
            replay_sim_exhaustion((first,bad),p,limits,pos,None,qp)
        later=T+timedelta(minutes=30)
        stale=replace(first,decision=later,quote=replace(q,event_time_utc=later,first_known_utc=later))
        with self.assertRaisesRegex(ValueError,"RETROACTIVE"):
            replay_sim_exhaustion((stale,last),p,limits,pos,None,qp)
