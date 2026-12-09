"""Partial-grid causal price evidence regressions."""
from unittest import TestCase
from decimal import Decimal
from test_mfx_p970_civil_day_evidence import H, START, source


def prices(o=10, hi=11, lo=9, c=10):
    return tuple(Decimal(x) for x in (o,hi,lo,c))


class P1030Tests(TestCase):
    def test_missing_hour_is_not_given_an_ohlc_envelope(self):
        from tools.mfx_p1030_partial_price_evidence import m5_hour_prices
        raw,commits=source(4,missing=(1,))
        out=m5_hour_prices(raw,commits)
        self.assertEqual(set(out),{START,START+2*H,START+3*H})
        self.assertEqual(out[START],(commits[0][0],prices()))
