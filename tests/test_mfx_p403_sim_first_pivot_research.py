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
