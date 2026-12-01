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
