"""Hermetic remaining-entry qualitative owner-review tests."""
from dataclasses import replace
import unittest

from mfx_research.p043_remaining_entry_source_gaps import read_remaining_entry_gap_report
from mfx_research.p381_remaining_entry_owner_review import compile_entry_phase_inventory


class EntryPhaseReviewTests(unittest.TestCase):
    def test_p381_inventory_preserves_original_and_design_only_source_anchors(self):
        r = compile_entry_phase_inventory()
        self.assertEqual(r, compile_entry_phase_inventory())
        self.assertEqual(len(r.slots), 56)
        self.assertEqual(len(r.inventory_sha256), 64)
        self.assertEqual(sum(s.source_paragraph_index is not None for s in r.slots), 52)
        self.assertEqual({s.label for s in r.slots if s.source_paragraph_index is None},
                         {"FX-B9"})
        self.assertEqual(len({(s.label, s.phase) for s in r.slots}), 56)
        self.assertEqual((r.approved_numeric_rules, r.original_b2s2_numeric_obligations_pending),
                         (0, 36))
        self.assertFalse(r.may_publish or r.may_trade)
        with self.assertRaises(ValueError):
            compile_entry_phase_inventory(replace(read_remaining_entry_gap_report(),
                                                  qualitative_phase_review_slots=55))
