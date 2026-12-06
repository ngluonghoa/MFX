"""Hermetic P950+ H4 scarcity attribution, never source or trade approval."""
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal
from unittest import TestCase
from unittest.mock import patch

from test_mfx_p920_full_h4_readiness import h4_history, H4, HOUR
from test_a04_p66_readonly_m5_h4_live_parity import START


def _prices(values):
    return tuple((Decimal(str(h)), Decimal(str(l))) for h, l in values)


class PivotDeficitTests(TestCase):
    def test_p950_original_input_excludes_late_seal_and_keeps_exact_16(self):
        from tools.mfx_p950_h4_pivot_deficit import causal_deficit_inputs
        history = h4_history(17)
        history = history[:-1] + ((history[-1][0] + timedelta(minutes=20), history[-1][1]),)
        end = START + 69 * HOUR
        commits = ((end + timedelta(minutes=7), end),)
        with patch("tools.mfx_p950_h4_pivot_deficit.pretrigger_structure",
                   return_value=("PIVOTS_INSUFFICIENT",)):
            row, = causal_deficit_inputs(commits, history)
        self.assertEqual((row.setup_index, row.tail_count, row.tail_has_gap), (0, 16, False))
        self.assertEqual(row.rows[-1][1], history[-2][1][0])
        self.assertTrue(all(known <= row.cutoff for known, _ in row.rows))
        self.assertNotIn(history[-1][1][0], tuple(b for _, b in row.rows))
