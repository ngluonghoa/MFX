"""Source-only pivot obstruction regression tests."""
from unittest import TestCase

from test_mfx_p990_daily_pivot_deficit import rows_for
from test_mfx_p970_civil_day_evidence import H
from tools.mfx_p1010_source_witness_obstruction import counterpart_day_states


def slots(rows):
    return {r.day+i*H: r.known for r in rows for i in range(24)}


class P1010Tests(TestCase):
    def test_counterpart_day_grid_distinguishes_missing_and_late(self):
        rows = rows_for((11, 13, 11), (9, 7, 9))
        cutoff = rows[-1].day+24*H
        self.assertEqual(counterpart_day_states(rows, rows[:2], slots(rows[:2]),
                                                cutoff=cutoff, step=H),
                         ("COMPLETE_VISIBLE", "COMPLETE_VISIBLE", "NO_ARCHIVE_SLOTS"))
        self.assertEqual(counterpart_day_states(rows, rows, slots(rows),
                                                cutoff=cutoff, step=H)[-1],
                         "FULL_GRID_NOT_YET_SEALED")


class P1011Tests(TestCase):
    def test_eventual_window_never_bridges_missing_neighbor(self):
        from tools.mfx_p1010_source_witness_obstruction import eventual_window
        rows = rows_for((11, 13, 11), (9, 7, 9))
        other = rows_for((13, 12, 11), (9, 7, 9))
        self.assertEqual(eventual_window(rows, rows[::2], 1), ("INCOMPLETE", None))
        self.assertEqual(eventual_window(rows, rows, 1), ("EXACT", "DUAL_EXTREME"))
        self.assertEqual(eventual_window(rows, other, 1), ("OHLC_DIFF", "LOW"))
