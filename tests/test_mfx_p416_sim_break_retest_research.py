"""Hermetic E05 B5/S7 breakout/retest research."""
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import unittest

from forex_trading.market_data import (
    BarCoverage, BarLifecycle, BarSide, MarketBar, MarketBarKey,
    Observation, SourceQuality, Timeframe,
)
from mfx_research.confirmed_swings import SyntheticPivotParameters
from mfx_research.p416_sim_break_retest_research import (
    BreakRetestBars, BreakRetestPolicy, validate_break_retest_windows,
)

D = Decimal
T = datetime(2026, 11, 10, 8, tzinfo=timezone.utc)


def make_bar(tf, end, high, low, close):
    span = {Timeframe.H4: timedelta(hours=4), Timeframe.H1: timedelta(hours=1),
            Timeframe.M15: timedelta(minutes=15)}[tf]
    key = MarketBarKey("SIM:EURUSD", tf, end-span, end, "SIM:UTC-CLOSED",
                       "SIM:AGG", BarSide.MID)
    obs = Observation("SIM:OFFLINE", "SIM:"+tf.value, "SIM:IN_MEMORY", "SIM:REV1",
                      "b"*64, end, end, "SIM:UTC", "SYNTHETIC_ONLY")
    return MarketBar(key, obs, 1, end, D(close), D(high), D(low), D(close),
                     BarLifecycle.CLOSED, BarCoverage.COMPLETE, SourceQuality.VERIFIED)


def fixture():
    context = (("1.105","1.090","1.100"),("1.120","1.100","1.110"),
               ("1.110","1.095","1.105"),("1.115","1.100","1.110"),
               ("1.135","1.115","1.130"))
    h4 = tuple(make_bar(Timeframe.H4,T-timedelta(hours=4*(len(context)-1-i)),*v)
               for i,v in enumerate(context))
    h1 = tuple(make_bar(Timeframe.H1,T-timedelta(hours=len(context)-1-i),*v)
               for i,v in enumerate(context))
    triggers = (("1.130","1.118","1.122"),("1.127","1.117","1.124"),
                ("1.137","1.123","1.134"))
    m15 = tuple(make_bar(Timeframe.M15,T+timedelta(minutes=15*(i+1)),*v)
                for i,v in enumerate(triggers))
    p = BreakRetestPolicy("SIM:P416",SyntheticPivotParameters("SIM:HTF",1,1),
                          2,12,D("0.25"),D("1.5"))
    return BreakRetestBars(h4,h1,m15),p,T+timedelta(minutes=45)


class BreakRetestTests(unittest.TestCase):
    def test_p416_exact_preknown_breakout_windows_and_explicit_retest_policy(self):
        data,p,decision=fixture()
        self.assertEqual(validate_break_retest_windows(data,p,decision),T)
        with self.assertRaisesRegex(ValueError,"BOUNDED"):
            validate_break_retest_windows(replace(data,retest=list(data.retest)),p,decision)
        with self.assertRaisesRegex(ValueError,"PREBREAK"):
            replace(p,h1_tr_period=True)
        with self.assertRaisesRegex(ValueError,"WINDOW"):
            replace(p,max_retest_bars=129)
        late=replace(data.h4[-1],observation=replace(data.h4[-1].observation,
                     retrieved_at_utc=T+timedelta(seconds=1)))
        with self.assertRaises(ValueError):
            validate_break_retest_windows(replace(data,h4=data.h4[:-1]+(late,)),p,decision)

    def test_p417_pivot_is_strictly_confirmed_before_breakout_bar_opens(self):
        from mfx_research.p416_sim_break_retest_research import preknown_breakout_pivots
        data,p,decision=fixture()
        for level in preknown_breakout_pivots("B5",data,p,decision):
            self.assertEqual((level.index,level.price),(1,D("1.120")))
            self.assertLess(level.known_at,T)
        old=data.h1[2]
        late=replace(old,observation=replace(old.observation,retrieved_at_utc=T-timedelta(minutes=30)))
        modified=replace(data,h1=data.h1[:2]+(late,)+data.h1[3:])
        self.assertIsNone(preknown_breakout_pivots("B5",modified,p,decision)[1])
        with self.assertRaisesRegex(ValueError,"ONLY_E05"):
            preknown_breakout_pivots("S5",data,p,decision)

    def test_p418_breakout_requires_actual_crossing_and_binds_event_identity(self):
        from mfx_research.p416_sim_break_retest_research import observe_breakout_events
        data,p,decision=fixture()
        h4,h1=observe_breakout_events("B5",data,p,decision)
        self.assertNotEqual(h4.event_id,h1.event_id)
        self.assertEqual((h1.pivot.price,h1.event_end,h1.known_at),(D("1.120"),T,T))
        self.assertEqual(observe_breakout_events("S7",data,p,decision),(None,None))
        last=replace(data.h1[-1],close=D("1.120"))
        self.assertIsNone(observe_breakout_events(
            "B5",replace(data,h1=data.h1[:-1]+(last,)),p,decision)[1])
        prior=data.h1[-2]
        late=replace(prior,observation=replace(prior.observation,retrieved_at_utc=T-timedelta(minutes=30)))
        self.assertIsNone(observe_breakout_events(
            "B5",replace(data,h1=data.h1[:-2]+(late,data.h1[-1])),p,decision)[1])

    def test_p419_context_requires_both_breakouts_and_excludes_breakout_from_tr(self):
        from mfx_research.p416_sim_break_retest_research import compute_break_retest_context
        data,p,decision=fixture()
        context=compute_break_retest_context("B5",data,p,decision)
        self.assertEqual((context.prebreak_mean_tr,context.known_at),(D("0.015"),T))
        wide=replace(data.h1[-1],high=D("1.150"))
        changed=compute_break_retest_context("B5",replace(data,h1=data.h1[:-1]+(wide,)),p,decision)
        self.assertEqual(changed.prebreak_mean_tr,context.prebreak_mean_tr)
        self.assertNotEqual(changed.h1.event_id,context.h1.event_id)
        weak=replace(data.h4[-1],close=D("1.120"))
        self.assertIsNone(compute_break_retest_context(
            "B5",replace(data,h4=data.h4[:-1]+(weak,)),p,decision))

    def test_p420_watch_is_first_bounded_retest_and_rejects_excess_adverse_depth(self):
        from mfx_research.p416_sim_break_retest_research import observe_retest_watch
        data,p,decision=fixture()
        watch=observe_retest_watch("B5",data,p,decision)
        self.assertEqual((watch.index,watch.level,watch.tolerance,watch.known_at),
                         (0,D("1.120"),D("0.00375"),T+timedelta(minutes=15)))
        deep=replace(data.retest[0],low=D("1.110"))
        self.assertIsNone(observe_retest_watch(
            "B5",replace(data,retest=(deep,)+data.retest[1:]),p,decision))
        tight=replace(p,retest_tr_multiple=D("0.1"))
        self.assertIsNone(observe_retest_watch("B5",data,tight,decision))

    def test_p421_early_reclaims_old_pivot_on_touch_or_immediate_causal_next_bar(self):
        from mfx_research.p416_sim_break_retest_research import observe_retest_early
        data,p,decision=fixture()
        early=observe_retest_early("B5",data,p,decision)
        self.assertEqual((early.index,early.micro_level,early.known_at),
                         (0,D("1.130"),T+timedelta(minutes=15)))
        first=replace(data.retest[0],close=D("1.119"))
        changed=replace(data,retest=(first,)+data.retest[1:])
        self.assertEqual(observe_retest_early("B5",changed,p,decision).index,1)
        delayed=replace(first,observation=replace(first.observation,retrieved_at_utc=T+timedelta(minutes=16)))
        self.assertIsNone(observe_retest_early(
            "B5",replace(data,retest=(delayed,)+data.retest[1:]),p,decision))

    def test_p422_confirmation_requires_later_micro_cross_and_no_chasing(self):
        from mfx_research.p416_sim_break_retest_research import observe_retest_geometry_confirm
        data,p,decision=fixture()
        confirm=observe_retest_geometry_confirm("B5",data,p,decision)
        self.assertEqual((confirm.index,confirm.close,confirm.distance_from_pivot,confirm.known_at),
                         (2,D("1.134"),D("0.014"),T+timedelta(minutes=45)))
        self.assertIsNone(observe_retest_geometry_confirm(
            "B5",data,replace(p,chase_tr_multiple=D("0.5")),decision))
        late=replace(data.retest[1],observation=replace(data.retest[1].observation,
                     retrieved_at_utc=T+timedelta(minutes=31)))
        self.assertIsNone(observe_retest_geometry_confirm(
            "B5",replace(data,retest=(data.retest[0],late,data.retest[2])),p,decision))

    def test_p423_explicit_sim_cost_and_short_risk_gate(self):
        from mfx_research.p416_sim_break_retest_research import (
            RetestRiskPolicy, evaluate_retest_sim_risk,
        )
        data,p,decision=fixture()
        risk=RetestRiskPolicy("SIM:TEST",D("0.001"),D("0.1"),True)
        witness=evaluate_retest_sim_risk("B5",data,p,decision,risk)
        self.assertEqual((witness.invalidation_level,witness.risk_distance),
                         (D("1.11625"),D("0.01775")))
        self.assertIsNone(evaluate_retest_sim_risk(
            "B5",data,p,decision,replace(risk,round_trip_cost=D("0.002"))))
        def mirror(b):
            k=D("2.300")
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        reflected=BreakRetestBars(*(tuple(mirror(b) for b in rows)
                                    for rows in (data.h4,data.h1,data.retest)))
        self.assertEqual(evaluate_retest_sim_risk("S7",reflected,p,decision,risk).risk_distance,
                         witness.risk_distance)
        self.assertIsNone(evaluate_retest_sim_risk(
            "S7",reflected,p,decision,replace(risk,short_risk_allowed=False)))
        with self.assertRaises(TypeError):
            evaluate_retest_sim_risk("S7",reflected,p,decision,None)
        with self.assertRaises(TypeError):
            replace(risk,short_risk_allowed=1)
        with self.assertRaises(ValueError):
            replace(risk,round_trip_cost=D("NaN"))

    def test_p424_e05_anchors_digest_and_geometry_without_risk_authority(self):
        from mfx_research.p416_sim_break_retest_research import (
            RetestRiskPolicy, compute_break_retest_receipt,
        )
        data,p,decision=fixture()
        risk=RetestRiskPolicy("SIM:TEST",D("0.001"),D("0.1"),True)
        a=compute_break_retest_receipt("B5",data,p,decision,risk)
        b=compute_break_retest_receipt("S7",data,p,decision,risk)
        self.assertEqual(a.phase_anchors,(62,63,64,65))
        self.assertEqual(b.phase_anchors,(172,173,174,175))
        self.assertEqual(a.phase_flags,(True,True,True,True))
        self.assertEqual(b.phase_flags,(False,False,False,False))
        self.assertEqual((a.action,a.source_numeric_approved,a.release_ready),
                         ("NO_SIGNAL",False,False))
        blocked=compute_break_retest_receipt(
            "B5",data,p,decision,replace(risk,round_trip_cost=D("0.002")))
        self.assertEqual(blocked.geometry,a.geometry)
        self.assertEqual(blocked.phase_flags,(True,True,True,False))
        self.assertNotEqual(a.input_sha256,blocked.input_sha256)

    def test_p425_typed_rebuild_rejects_forged_flags_cost_and_signal(self):
        from mfx_research.p416_sim_break_retest_research import (
            RetestRiskPolicy, compute_break_retest_receipt, summarize_break_retest_research,
        )
        data,p,decision=fixture()
        risk=RetestRiskPolicy("SIM:TEST",D("0.001"),D("0.1"),True)
        a=compute_break_retest_receipt("B5",data,p,decision,risk)
        s=summarize_break_retest_research(a,"B5",data,p,decision,risk)
        self.assertEqual(s,{"rule":"B5","observed_phase_count":4,"research_only":True,
                            "source_numeric_approved":False,"release_ready":False,"action":"NO_SIGNAL"})
        for forged in (replace(a,phase_flags=(1,1,1,1)),replace(a,action="BUY"),
                       replace(a,source_numeric_approved=0),replace(a,risk=None)):
            with self.assertRaisesRegex(ValueError,"MISMATCH"):
                summarize_break_retest_research(forged,"B5",data,p,decision,risk)
        with self.assertRaisesRegex(ValueError,"MISMATCH"):
            summarize_break_retest_research(a,"B5",data,p,decision,replace(risk,round_trip_cost=D("0.002")))

    def test_p426_reflected_e05_pair_preserves_geometry_and_explicit_short_risk(self):
        from mfx_research.p416_sim_break_retest_research import (
            RetestRiskPolicy, compute_paired_break_retest_research,
        )
        data,p,decision=fixture()
        risk=RetestRiskPolicy("SIM:TEST",D("0.001"),D("0.1"),True)
        def mirror(b):
            k=D("2.300")
            return replace(b,open=k-b.open,high=k-b.low,low=k-b.high,close=k-b.close)
        reflected=BreakRetestBars(*(tuple(mirror(b) for b in rows)
                                    for rows in (data.h4,data.h1,data.retest)))
        a=compute_paired_break_retest_research(data,p,decision,risk)
        b=compute_paired_break_retest_research(reflected,p,decision,risk)
        self.assertEqual(a.long.phase_flags,b.short.phase_flags)
        self.assertEqual(a.short.phase_flags,b.long.phase_flags)
        self.assertEqual(a.long.risk.cost_to_risk,b.short.risk.cost_to_risk)
        self.assertEqual(b.short.phase_flags,(True,True,True,True))
        self.assertFalse(a.dual_confirm_conflict or b.dual_confirm_conflict)
        blocked=compute_paired_break_retest_research(
            reflected,p,decision,replace(risk,short_risk_allowed=False))
        self.assertEqual(blocked.short.phase_flags,(True,True,True,False))
        self.assertEqual((a.action,b.action,blocked.action),("NO_SIGNAL",)*3)

    def test_p427_paired_e05_rebuild_rejects_reversal_and_forged_release(self):
        from mfx_research.p416_sim_break_retest_research import (
            RetestRiskPolicy, compute_paired_break_retest_research, verify_paired_break_retest_research,
        )
        data,p,decision=fixture()
        risk=RetestRiskPolicy("SIM:TEST",D("0.001"),D("0.1"),True)
        a=compute_paired_break_retest_research(data,p,decision,risk)
        self.assertEqual(verify_paired_break_retest_research(a,data,p,decision,risk),a)
        for forged in (replace(a,long=a.short,short=a.long),
                       replace(a,dual_confirm_conflict=0),replace(a,release_ready=True),
                       replace(a,action="SELL")):
            with self.assertRaisesRegex(ValueError,"MISMATCH"):
                verify_paired_break_retest_research(forged,data,p,decision,risk)

    def test_p428_causal_prefix_replay_rejects_rewritten_and_already_open_bars(self):
        from mfx_research.p416_sim_break_retest_research import (
            RetestRiskPolicy, BreakRetestReplayWindow, replay_break_retest_research,
        )
        data,p,decision=fixture()
        risk=RetestRiskPolicy("SIM:TEST",D("0.001"),D("0.1"),True)
        prior=BreakRetestReplayWindow(replace(data,retest=data.retest[:2]),T+timedelta(minutes=30))
        current=BreakRetestReplayWindow(data,decision)
        a,b=replay_break_retest_research((prior,current),p,risk)
        self.assertEqual(a.long.phase_flags,(True,True,True,False))
        self.assertEqual(b.long.phase_flags,(True,True,True,True))
        self.assertEqual(a.long.watch,b.long.watch)
        altered=replace(data.retest[0],high=D("1.131"))
        changed=replace(current,bars=replace(data,retest=(altered,)+data.retest[1:]))
        with self.assertRaisesRegex(ValueError,"HISTORY_REWRITE"):
            replay_break_retest_research((prior,changed),p,risk)
        with self.assertRaisesRegex(ValueError,"ALREADY_OPEN"):
            replay_break_retest_research((replace(prior,decision_utc=prior.decision_utc+timedelta(seconds=1)),
                                          current),p,risk)
