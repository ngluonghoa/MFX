"""P1148 original clock partition and private D1 context reuse regressions."""
import json
from datetime import timedelta
from unittest import TestCase

from mfx_research.unified_modes import MfxMode
from test_mfx_p278_d1_vintage_research import BASE, row, snap
from test_mfx_p940_full_d1_joint import clocks
from tools.mfx_p1148_chronological_vintage_custody import (
    chronological_vintage_custody, reconcile_ordinal_capacity,
)
from tools.mfx_p1144_option_b_ordinal_research import observed_ordinal_trend_research


class P1148Tests(TestCase):
    def test_equal_decision_clock_never_split_and_late_vintage_not_backfilled(self):
        sequence = clocks(6)
        sequence = sequence[:3] + ((sequence[4][0], sequence[3][1]),) + sequence[4:]
        first = snap(BASE, (row(23), row(24), row(25)))
        late = snap(sequence[-1][0], (row(24), row(25, high="12")))
        history = ((BASE, first), (sequence[-1][0], late))
        result = chronological_vintage_custody(sequence, history)
        self.assertEqual((result["decision_clock_blocks"], result["calibration_clock_blocks"],
                          result["evaluation_clock_blocks"]), (5, 3, 2))
        self.assertEqual((result["calibration"]["setups"], result["evaluation"]["setups"]), (3, 3))
        self.assertEqual(result["shared_vintages"], 1)
        self.assertEqual(result["evaluation_setups_reusing_calibration_vintage"], 3)
        self.assertNotIn(first.identity, json.dumps(result))
        self.assertNotIn("2026-11-25", json.dumps(result))
        self.assertFalse(result["untouched_oos_claimed"])
        self.assertFalse(result["outcomes_evaluated"])

    def test_distinct_vintage_shared_row_variants_and_capacity_reconciliation(self):
        sequence = clocks(6)
        first = snap(BASE, (row(18), row(19, high="12"), row(20, low="7"),
                            row(21, high="13"), row(22, low="8"), row(23), row(24), row(25)))
        change = sequence[3][0]
        second = snap(change, first.rows[:-1] + (row(25, high="12"),))
        history = ((BASE, first), (change, second))
        result = chronological_vintage_custody(sequence, history)
        self.assertEqual(result["shared_vintages"], 0)
        self.assertEqual(result["shared_labels"], 8)
        self.assertEqual(result["shared_label_variants"], 7)
        self.assertEqual(result["evaluation_setups_reusing_calibration_variant"], 2)
        self.assertEqual(result["evaluation_setups_reusing_calibration_vintage"], 0)
        ordinal = observed_ordinal_trend_research(sequence, (), history)
        reconcile_ordinal_capacity(result, ordinal)
        result["evaluation"]["fresh_ordinal_capacity_joint"]["1"] += 1
        with self.assertRaisesRegex(ValueError, "P1148_ORDINAL_CAPACITY_DRIFT"):
            reconcile_ordinal_capacity(result, ordinal)

    def test_empty_single_block_and_production_denied(self):
        empty = chronological_vintage_custody((), ())
        self.assertEqual(empty["decision_clock_blocks"], 0)
        self.assertEqual(empty["evaluation"]["setups"], 0)
        single = chronological_vintage_custody(clocks(), ())
        self.assertEqual(single["calibration"]["setups"], 1)
        self.assertEqual(single["evaluation"]["setups"], 0)
        self.assertFalse(single["may_trade"])
        with self.assertRaisesRegex(ValueError, "PRODUCTION_PROFILE"):
            chronological_vintage_custody((), (), mode=MfxMode.PRODUCTION)
