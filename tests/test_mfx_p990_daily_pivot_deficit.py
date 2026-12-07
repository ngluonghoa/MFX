"""Causal pivot attribution, separate from trading or source admission."""
from datetime import timedelta
from dataclasses import replace
from decimal import Decimal
from unittest import TestCase
from test_mfx_p970_civil_day_evidence import START, H, source, SEAL_DELAY
from tools.mfx_p970_civil_day_evidence import m5_days
from tools.mfx_p990_daily_pivot_deficit import candidate_reasons


def rows_for(hi, lo):
    rows = m5_days(*source(24*len(hi)))
    return tuple(replace(r,prices=(Decimal(10),Decimal(h),Decimal(l),Decimal(10)))
                 for r,h,l in zip(rows,hi,lo))


class P990Tests(TestCase):
    def test_strict_dual_and_tie_rejections_are_distinct(self):
        self.assertEqual(candidate_reasons(rows_for((11,13,11),(9,7,9)),1),{1:"DUAL_EXTREME"})
        self.assertEqual(candidate_reasons(rows_for((11,13,13),(9,9,9)),1),{1:"BOTH_TIE"})
        self.assertEqual(candidate_reasons(rows_for((11,13,11),(9,9,9)),1),{1:"HIGH"})
        with self.assertRaisesRegex(ValueError,"P990_GAP"):
            candidate_reasons(rows_for((11,12,11),(9,9,9))[::2],1)
