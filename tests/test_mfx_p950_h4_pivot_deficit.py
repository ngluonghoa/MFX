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

    def test_p951_strict_pivot_deficit_disjoint_and_not_a_signal(self):
        from tools.mfx_p950_h4_pivot_deficit import strict_deficit_kind, scarcity_partition
        self.assertEqual(strict_deficit_kind(_prices([(5,1),(6,2),(7,3)])), "BOTH_SHORT")
        self.assertEqual(strict_deficit_kind(_prices([(5,1),(7,2),(5,3),(7,4),(5,5)])), "LOW_SHORT")
        self.assertEqual(strict_deficit_kind(_prices([(9,3),(8,1),(7,3),(6,1),(5,3)])), "HIGH_SHORT")
        self.assertEqual(scarcity_partition(()), {"setups": 0, "states": {}})

    def test_p952_equal_neighbor_is_obstruction_only_if_no_stronger_neighbor(self):
        from tools.mfx_p950_h4_pivot_deficit import tie_obstruction
        self.assertEqual(tie_obstruction(_prices([(5,1),(5,1),(4,2)])),
                         {"high_tie_only": 1, "low_tie_only": 1, "both_tie_only": 1})
        self.assertEqual(tie_obstruction(_prices([(5,2),(5,2),(6,1)])),
                         {"high_tie_only": 0, "low_tie_only": 0, "both_tie_only": 0})

    def test_p953_dual_outside_bars_are_never_actual_strict_pivots(self):
        from tools.mfx_p950_h4_pivot_deficit import outside_bar_obstruction
        x = outside_bar_obstruction(_prices([(5,3),(8,1),(5,3),(8,1),(5,3)]))
        self.assertEqual((x["suppressed_outside"], x["actual_highs"], x["actual_lows"]), (2, 0, 0))
        self.assertTrue(x["hypothetical_dual_capacity_only"])
        self.assertFalse(x["actual_capacity"])

    def test_p954_boundary_extrema_are_counted_only_as_unconfirmed(self):
        from tools.mfx_p950_h4_pivot_deficit import edge_obstruction, _strict_counts
        p = _prices([(8,1),(5,3),(9,2)])
        self.assertEqual(edge_obstruction(p), {"first_high": True, "first_low": True,
                                               "last_high": True, "last_low": True})
        self.assertEqual(_strict_counts(p), (0, 0))
        self.assertFalse(any(edge_obstruction(p[:1]).values()))

    def test_p955_right_witness_uses_latest_neighbor_archive_clock(self):
        from tools.mfx_p950_h4_pivot_deficit import PrivatePivotInput, pivot_witness_exposure
        base = h4_history(3)
        rows = tuple((known, replace(bars[0], high=high))
                     for (known, bars), high in zip(base, ("1.10100", "1.10500", "1.10200")))
        cutoff = START + 13 * HOUR
        row = PrivatePivotInput(0, cutoff, cutoff + HOUR, rows, 3, False)
        result = pivot_witness_exposure((row,))
        self.assertEqual(result["confirmed_high_exposures"], 1)
        self.assertEqual(result["maximum_archive_delay_seconds"], 600)
        self.assertFalse(result["publisher_first_known_verified"])
        with self.assertRaisesRegex(ValueError, "P955_RIGHT_WITNESS_CLOCK_DRIFT"):
            pivot_witness_exposure((replace(row, cutoff=START + 12 * HOUR),))

    def test_p956_repeated_setups_do_not_inflate_unique_input_windows(self):
        from tools.mfx_p950_h4_pivot_deficit import PrivatePivotInput, repeated_window_exposure
        rows = tuple((k, b[0]) for k, b in h4_history(3))
        c = START + 13 * HOUR
        row = PrivatePivotInput(0, c, c + HOUR, rows, 3, False)
        result = repeated_window_exposure((row, replace(row, setup_index=1),
                                          replace(row, setup_index=2, rows=rows[1:])))
        self.assertEqual((result["setups"], result["distinct_input_windows"],
                          result["repeated_setup_exposures"], result["max_setups_per_window"]),
                         (3, 2, 1, 2))
        self.assertFalse(result["independent_samples_inferred"])

    def test_p957_width_sensitivity_keeps_same_original_input_and_no_selection(self):
        from tools.mfx_p950_h4_pivot_deficit import PrivatePivotInput, width_sensitivity
        base = h4_history(5)
        rows = tuple((known, replace(bars[0], high=high))
                     for (known, bars), high in zip(base,
                         ("1.10300","1.10100","1.10500","1.10200","1.10400")))
        cutoff = START + 21 * HOUR
        row = PrivatePivotInput(0, cutoff, cutoff + HOUR, rows, 5, False)
        result = width_sensitivity((row,))
        self.assertEqual(result["one_one_highs"], 1)
        self.assertEqual(result["two_two_highs"], 1)
        self.assertEqual(result["two_two_capacity"], 0)
        self.assertFalse(result["alternative_numeric_policy_selected"])

    def test_p958_late_right_confirmation_is_only_a_decision_transition(self):
        from tools.mfx_p950_h4_pivot_deficit import PrivatePivotInput, decision_pivot_transition
        base = h4_history(3)
        history = tuple((known, (replace(bars[0], high=high),))
                        for (known, bars), high in zip(base, ("1.10100","1.10500","1.10200")))
        rows = tuple((known, bars[0]) for known, bars in history[:2])
        cutoff = START + 12 * HOUR
        row = PrivatePivotInput(0, cutoff, cutoff + HOUR, rows, 2, False)
        result = decision_pivot_transition((row,), history)
        self.assertEqual((result["fresh_decision"], result["input_changed"],
                          result["gained_pivot_exposures"], result["lost_pivot_exposures"]), (1, 1, 1, 0))
        self.assertFalse(result["original_setup_reclassified"])
