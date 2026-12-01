"""Hermetic first-pivot structural reversal research tests."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest

from forex_trading.market_data import (
    BarCoverage, BarLifecycle, BarSide, MarketBar, MarketBarKey,
    Observation, SourceQuality, Timeframe,
)
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p403_sim_first_pivot_research import (
    FirstPivotBars, FirstPivotPolicy, _validate_windows,
)

D = Decimal
T = datetime(2026, 11, 10, 8, tzinfo=timezone.utc)


def bar(tf, end, h, low, close):
    span = {Timeframe.H4: timedelta(hours=4), Timeframe.H1: timedelta(hours=1),
            Timeframe.M15: timedelta(minutes=15)}[tf]
    key = MarketBarKey("SIM:EURUSD", tf, end-span, end, "SIM:UTC-CLOSED",
                       "SIM:AGG", BarSide.MID)
    obs = Observation("SIM:OFFLINE", "SIM:"+tf.value, "SIM:IN_MEMORY", "SIM:REV1",
                      "a"*64, end, end, "SIM:UTC", "SYNTHETIC_ONLY")
    return MarketBar(key, obs, 1, end, D(close), D(h), D(low), D(close),
                     BarLifecycle.CLOSED, BarCoverage.COMPLETE, SourceQuality.VERIFIED)


def fixture():
    # Descending swings followed by the first close above the latest prior high.
    values = (("1.120","1.100","1.110"), ("1.130","1.110","1.120"),
              ("1.110","1.090","1.100"), ("1.120","1.100","1.110"),
              ("1.100","1.080","1.090"), ("1.115","1.095","1.105"),
              ("1.105","1.085","1.095"), ("1.125","1.100","1.120"))
    h4 = tuple(bar(Timeframe.H4,T-timedelta(hours=4*(len(values)-1-i)),*v)
               for i,v in enumerate(values))
    h1 = tuple(bar(Timeframe.H1,T-timedelta(hours=len(values)-1-i),*v)
               for i,v in enumerate(values))
    mvals = (("1.124","1.110","1.120"),("1.120","1.100","1.110"),
             ("1.122","1.105","1.118"),("1.130","1.115","1.125"))
    m15 = tuple(bar(Timeframe.M15,T+timedelta(minutes=15*(i+1)),*v)
                for i,v in enumerate(mvals))
    p = FirstPivotPolicy("SIM:P403", SyntheticPivotParameters("SIM:HTF",1,1),
                         SyntheticPivotParameters("SIM:M15",1,1))
    return FirstPivotBars(h4,h1,m15), p, T+timedelta(minutes=61)


class FirstPivotResearchTests(unittest.TestCase):
    def test_p403_exact_preknown_multitimeframe_reversal_context(self):
        data,p,decision=fixture()
        self.assertEqual(_validate_windows(data,p,decision),T)
        for bad in (replace(data,hourly=list(data.hourly)),
                    replace(data,pullback_m15=data.pullback_m15[:2])):
            with self.assertRaisesRegex(ValueError,"BOUNDED"):
                _validate_windows(bad,p,decision)
        late=replace(data.four_hour[-1],observation=replace(data.four_hour[-1].observation,
                     retrieved_at_utc=T+timedelta(seconds=1)))
        with self.assertRaises(ValueError):
            _validate_windows(replace(data,four_hour=data.four_hour[:-1]+(late,)),p,decision)
        with self.assertRaises(TypeError):
            replace(p,pullback=object())


    def test_p404_pivots_exclude_reversal_bar_and_late_right_bar_retrieval(self):
        from mfx_research.p403_sim_first_pivot_research import preknown_structure_pivots
        data,p,decision=fixture()
        scans=preknown_structure_pivots(data,p,decision)
        for scan,bars in zip(scans,(data.four_hour,data.hourly)):
            self.assertEqual(tuple(x.index for x in scan),(1,2,3,4,5))
            self.assertTrue(all(x.known_at<=bars[-1].key.bar_start_utc for x in scan))
            self.assertEqual(scan[-1].price,D("1.115"))
        late=replace(data.hourly[-2],observation=replace(data.hourly[-2].observation,
                     retrieved_at_utc=T-timedelta(minutes=30)))
        scans=preknown_structure_pivots(replace(data,hourly=data.hourly[:-2]+(late,data.hourly[-1])),p,decision)
        self.assertEqual(tuple(x.index for x in scans[1]),(1,2,3,4))


    def test_p405_reversal_requires_preknown_prior_trend_and_closed_crossing(self):
        from mfx_research.p403_sim_first_pivot_research import observe_reversal_context
        data,p,decision=fixture()
        a,b=observe_reversal_context("B4",data,p,decision)
        for item in (a,b):
            self.assertIsNotNone(item)
            self.assertEqual((item.break_level,item.invalidation_level,item.known_at),
                             (D("1.115"),D("1.080"),T))
        self.assertEqual(observe_reversal_context("S5",data,p,decision),(None,None))
        weak=replace(data.hourly[-1],close=D("1.115"))
        a,b=observe_reversal_context("B4",replace(data,hourly=data.hourly[:-1]+(weak,)),p,decision)
        self.assertIsNotNone(a)
        self.assertIsNone(b)

    def test_p406_requires_two_agreed_reversals(self):
        from mfx_research.p403_sim_first_pivot_research import agreed_reversal_context
        data,p,decision=fixture()
        context=agreed_reversal_context("B4",data,p,decision)
        self.assertIsNotNone(context)
        self.assertEqual((context.invalidation_level,context.known_at),(D("1.080"),T))
        weak=replace(data.hourly[-1],close=D("1.115"))
        self.assertIsNone(agreed_reversal_context(
            "B4",replace(data,hourly=data.hourly[:-1]+(weak,)),p,decision))
        self.assertIsNone(agreed_reversal_context("S5",data,p,decision))

    def test_p407_first_pullback_preserves_structure_and_preknown_prior_close(self):
        from mfx_research.p403_sim_first_pivot_research import observe_first_pullback
        data,p,decision=fixture()
        watch=observe_first_pullback("B4",data,p,decision)
        self.assertEqual((watch.index,watch.known_at),(1,T+timedelta(minutes=30)))
        first=data.pullback_m15[0]
        breached=replace(first,low=D("1.080"))
        self.assertIsNone(observe_first_pullback(
            "B4",replace(data,pullback_m15=(breached,)+data.pullback_m15[1:]),p,decision))
        late=replace(first,observation=replace(first.observation,retrieved_at_utc=T+timedelta(minutes=16)))
        self.assertIsNone(observe_first_pullback(
            "B4",replace(data,pullback_m15=(late,)+data.pullback_m15[1:]),p,decision))

    def test_p408_first_pivot_needs_right_bars_and_cannot_recover_from_breach(self):
        from mfx_research.p403_sim_first_pivot_research import first_confirmed_pullback_pivot
        data,p,decision=fixture()
        pivot=first_confirmed_pullback_pivot("B4",data,p,decision)
        self.assertEqual((pivot.index,pivot.kind,pivot.price,pivot.known_at),
                         (1,"LOW",D("1.100"),T+timedelta(minutes=45)))
        later_policy=replace(p,pullback=SyntheticPivotParameters("SIM:MORE-RIGHT",1,2))
        longer=replace(data,pullback_m15=data.pullback_m15+(
            bar(Timeframe.M15,T+timedelta(minutes=75),"1.135","1.120","1.130"),))
        self.assertEqual(first_confirmed_pullback_pivot(
            "B4",longer,later_policy,T+timedelta(minutes=76)).known_at,T+timedelta(minutes=60))
        breach=replace(data.pullback_m15[1],low=D("1.070"))
        self.assertIsNone(first_confirmed_pullback_pivot(
            "B4",replace(data,pullback_m15=(data.pullback_m15[0],breach)+data.pullback_m15[2:]),p,decision))

    def test_p409_early_requires_first_right_confirmation_reclaim(self):
        from mfx_research.p403_sim_first_pivot_research import observe_first_pivot_early
        data,p,decision=fixture()
        early=observe_first_pivot_early("B4",data,p,decision)
        self.assertEqual((early.confirmation_index,early.micro_level,early.known_at),
                         (2,D("1.124"),T+timedelta(minutes=45)))
        right=replace(data.pullback_m15[2],close=D("1.109"))
        changed=replace(data,pullback_m15=data.pullback_m15[:2]+(right,data.pullback_m15[3]))
        self.assertIsNone(observe_first_pivot_early("B4",changed,p,decision))

    def test_p410_confirm_is_later_closed_crossing_with_preknown_level(self):
        from mfx_research.p403_sim_first_pivot_research import observe_first_pivot_confirm
        data,p,decision=fixture()
        self.assertEqual(observe_first_pivot_confirm("B4",data,p,decision),T+timedelta(minutes=60))
        right=data.pullback_m15[2]
        late=replace(right,observation=replace(right.observation,retrieved_at_utc=T+timedelta(minutes=46)))
        self.assertIsNone(observe_first_pivot_confirm(
            "B4",replace(data,pullback_m15=data.pullback_m15[:2]+(late,data.pullback_m15[3])),p,decision))
        last=replace(data.pullback_m15[-1],low=D("1.080"))
        self.assertIsNone(observe_first_pivot_confirm(
            "B4",replace(data,pullback_m15=data.pullback_m15[:-1]+(last,)),p,decision))

    def test_p411_exact_unapproved_source_anchors_and_full_input_digest(self):
        from mfx_research.p403_sim_first_pivot_research import compute_first_pivot_receipt
        data,p,decision=fixture()
        buy=compute_first_pivot_receipt("B4",data,p,decision)
        sell=compute_first_pivot_receipt("S5",data,p,decision)
        self.assertEqual(buy.phase_anchors,(51,52,53,54))
        self.assertEqual(sell.phase_anchors,(150,151,152,153))
        self.assertEqual(buy.phase_flags,(True,True,True,True))
        self.assertEqual(sell.phase_flags,(False,False,False,False))
        self.assertFalse(buy.source_numeric_approved)
        self.assertEqual(buy.action,"NO_SIGNAL")
        changed=compute_first_pivot_receipt("B4",data,p,decision+timedelta(seconds=1))
        self.assertNotEqual(buy.input_sha256,changed.input_sha256)

    def test_p412_exact_typed_rebuild_before_public_projection(self):
        from mfx_research.p403_sim_first_pivot_research import (
            compute_first_pivot_receipt, summarize_first_pivot_research,
        )
        data,p,decision=fixture()
        receipt=compute_first_pivot_receipt("B4",data,p,decision)
        summary=summarize_first_pivot_research(receipt,"B4",data,p,decision)
        self.assertEqual(summary,{"rule":"B4","observed_phase_count":4,"research_only":True,
                                  "source_numeric_approved":False,"release_ready":False,"action":"NO_SIGNAL"})
        for forged in (replace(receipt,source_numeric_approved=0),
                       replace(receipt,phase_flags=(1,1,1,1)),
                       replace(receipt,action="BUY"),replace(receipt,input_sha256="0"*64)):
            with self.assertRaisesRegex(ValueError,"MISMATCH"):
                summarize_first_pivot_research(forged,"B4",data,p,decision)

    def test_p413_reflected_first_pivot_is_mirrored_without_signal_authority(self):
        from mfx_research.p403_sim_first_pivot_research import compute_paired_first_pivot_research
        data,p,decision=fixture()
        def mirror(b):
            k=D("2.300")
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        reflected=FirstPivotBars(*(tuple(mirror(b) for b in bars)
                                  for bars in (data.four_hour,data.hourly,data.pullback_m15)))
        a=compute_paired_first_pivot_research(data,p,decision)
        b=compute_paired_first_pivot_research(reflected,p,decision)
        self.assertEqual(a.long.phase_flags,b.short.phase_flags)
        self.assertEqual(a.short.phase_flags,b.long.phase_flags)
        self.assertEqual(b.short.phase_flags,(True,True,True,True))
        self.assertEqual(a.long.confirm_known_at,b.short.confirm_known_at)
        self.assertFalse(a.dual_confirm_conflict or b.dual_confirm_conflict)
        self.assertEqual((a.action,b.action),("NO_SIGNAL","NO_SIGNAL"))

    def test_p414_paired_rebuild_rejects_reversed_sides_and_forged_authority(self):
        from mfx_research.p403_sim_first_pivot_research import (
            compute_paired_first_pivot_research, verify_paired_first_pivot_research,
        )
        data,p,decision=fixture()
        receipt=compute_paired_first_pivot_research(data,p,decision)
        self.assertEqual(verify_paired_first_pivot_research(receipt,data,p,decision),receipt)
        for forged in (replace(receipt,long=receipt.short,short=receipt.long),
                       replace(receipt,dual_confirm_conflict=0),
                       replace(receipt,release_ready=True)):
            with self.assertRaisesRegex(ValueError,"MISMATCH"):
                verify_paired_first_pivot_research(forged,data,p,decision)

    def test_p415_replay_expands_without_rewriting_known_first_pullback_history(self):
        from mfx_research.p403_sim_first_pivot_research import (
            FirstPivotReplayWindow, replay_first_pivot_research,
        )
        data,p,_=fixture()
        decision=T+timedelta(minutes=60)
        new_bar=bar(Timeframe.M15,T+timedelta(minutes=75),"1.135","1.120","1.130")
        expanded=replace(data,pullback_m15=data.pullback_m15+(new_bar,))
        old=FirstPivotReplayWindow(data,decision)
        new=FirstPivotReplayWindow(expanded,T+timedelta(minutes=76))
        first,second=replay_first_pivot_research((old,new),p)
        self.assertEqual(first.long.phase_flags,second.long.phase_flags)
        self.assertEqual(first.long.confirm_known_at,second.long.confirm_known_at)
        changed=replace(data.pullback_m15[0],high=D("1.125"))
        rewritten=replace(expanded,pullback_m15=(changed,)+expanded.pullback_m15[1:])
        with self.assertRaisesRegex(ValueError,"HISTORY_REWRITE"):
            replay_first_pivot_research((old,replace(new,data=rewritten)),p)
        with self.assertRaisesRegex(ValueError,"ALREADY_OPEN"):
            replay_first_pivot_research((replace(old,decision_utc=decision+timedelta(seconds=1)),new),p)
