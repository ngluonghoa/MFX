"""P1165 repeated snapshots cannot inflate independent sample evidence."""
import json
from dataclasses import replace
from datetime import timedelta
from unittest import TestCase

from test_mfx_p940_full_d1_joint import clocks
from test_mfx_p278_d1_vintage_research import BASE
from test_mfx_p1144_option_b_ordinal_research import candidate
from test_mfx_p1145_private_buffer_research import receipt, path
from tools.mfx_p1165_vintage_outcome_concentration import vintage_outcome_concentration


class P1165Tests(TestCase):
    def test_repeated_same_vintage_counted_once_per_outcome(self):
        seq = clocks(2)
        rows = tuple(replace(receipt(path(None), path(None)),
                             cutoff_utc=e-timedelta(minutes=45)) for _, e in seq)
        a = candidate()
        r = vintage_outcome_concentration(rows, seq, ((BASE, a),), (0, 1))
        self.assertEqual(r["visible_vintages"], 1)
        self.assertEqual(r["max_setups_per_vintage"], 2)
        self.assertEqual(r["profiles"]["0"]["INTACT_OBSERVED_GRID"],
                         {"distinct_visible_vintages": 1,
                          "maximum_side_exposures_in_one_vintage": 4,
                          "no_vintage_side_exposures": 0})
        self.assertNotIn(a.identity, json.dumps(r))
        self.assertFalse(r["independent_samples_inferred"])

    def test_absent_vintage_is_not_a_distinct_vintage(self):
        seq = clocks()
        row = replace(receipt(None, None), cutoff_utc=seq[0][1]-timedelta(minutes=45))
        r = vintage_outcome_concentration((row,), seq, (), (0,))
        self.assertEqual(r["visible_vintages"], 0)
        self.assertEqual(r["profiles"]["0"]["UNKNOWN"]["no_vintage_side_exposures"], 2)
