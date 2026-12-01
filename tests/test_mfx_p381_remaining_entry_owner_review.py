"""Hermetic remaining-entry qualitative owner-review tests."""
from dataclasses import replace
import unittest

from mfx_research.p043_remaining_entry_source_gaps import read_remaining_entry_gap_report
from mfx_research.p381_remaining_entry_owner_review import (
    compile_entry_phase_inventory, compile_entry_review_template,
)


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

    def test_p382_empty_template_binds_exact_source_inventory_without_approvals(self):
        import json
        template = compile_entry_review_template()
        self.assertEqual(template, json.loads(json.dumps(template)))
        self.assertEqual(template["proposal_rows"], [])
        self.assertEqual(template["source"]["inventory_sha256"],
                         compile_entry_phase_inventory().inventory_sha256)
        self.assertNotIn("owner_approved", json.dumps(template))
        self.assertNotIn("formula", json.dumps(template))

    def test_p383_envelope_rejects_duplicate_keys_oversize_and_source_drift(self):
        import json
        from mfx_research.p381_remaining_entry_owner_review import decode_entry_review_envelope
        template = compile_entry_review_template()
        self.assertEqual(decode_entry_review_envelope(json.dumps(template).encode()), template)
        for raw in (b'{"schema":1,"schema":2}', b'x' * 65537, b'[]', b''):
            with self.assertRaises(ValueError):
                decode_entry_review_envelope(raw)
        for name, value in (("proposal_rows", {}), ("proposal_rows", [{}] * 57),
                            ("submission_mode", "APPROVED"), ("owner_approved", True)):
            bad = dict(template, **{name: value})
            with self.assertRaises(ValueError):
                decode_entry_review_envelope(json.dumps(bad).encode())
        bad = compile_entry_review_template()
        bad["source"]["inventory_sha256"] = "0" * 64
        with self.assertRaises(ValueError):
            decode_entry_review_envelope(json.dumps(bad).encode())
