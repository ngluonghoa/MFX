"""Regression witnesses for unique daily pivot research."""
from unittest import TestCase

from test_mfx_p990_daily_pivot_deficit import rows_for
from test_mfx_p970_civil_day_evidence import H
from tools.mfx_p1000_pivot_witness_census import candidate_windows


class P1000Tests(TestCase):
    def test_candidate_window_binds_all_causal_days(self):
        rows = rows_for((11, 13, 11), (9, 9, 9))
        self.assertEqual(candidate_windows(rows, 1, cutoff=rows[-1].known),
                         {rows[1].day: ("HIGH", rows)})
        self.assertEqual(candidate_windows(rows, 1, cutoff=rows[-1].known-H), {})

class P1001Tests(TestCase):
    def test_repeated_candidate_is_not_independent_evidence(self):
        from tools.mfx_p1000_pivot_witness_census import candidate_multiplicity
        rows = rows_for((11, 13, 11), (9, 9, 9))
        cutoff = rows[-1].known
        out = candidate_multiplicity(rows, 1, (cutoff-H, cutoff, cutoff+H))
        self.assertEqual(out, {"unique_days": 1, "exposures": 2,
                              "unique_reasons": {"HIGH": 1},
                              "exposure_reasons": {"HIGH": 2},
                              "max_repetitions": 2})
