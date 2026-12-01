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

    def test_p384_anchors_preserve_original_and_design_only_slots(self):
        from mfx_research.p381_remaining_entry_owner_review import _anchor_proposals
        inventory = compile_entry_phase_inventory()
        original = next(s for s in inventory.slots if s.source_paragraph_index is not None)
        design = next(s for s in inventory.slots if s.label == "FX-B9")
        def row(s):
            return dict(label=s.label, phase=s.phase, source_scope=s.source_scope,
                        source_paragraph_index=s.source_paragraph_index,
                        source_context_sha256=s.source_context_sha256,
                        review_intent="SUGGEST_DEFER", formula=None, units=None,
                        causal_asof_notes=None, evidence_sha256=None, rationale="Pending review")
        self.assertEqual(tuple(s for s, _ in _anchor_proposals([row(original), row(design)], inventory)),
                         (original, design))
        for bad in (dict(row(original), label="B2"), dict(row(original), label="S2"),
                    dict(row(original), source_paragraph_index=True),
                    dict(row(design), source_paragraph_index=original.source_paragraph_index),
                    dict(row(design), source_scope=original.source_scope),
                    dict(row(original), source_context_sha256="0"*64)):
            with self.assertRaises(ValueError):
                _anchor_proposals([bad], inventory)
        with self.assertRaises(ValueError):
            _anchor_proposals([row(original), row(original)], inventory)

    def test_p385_proposal_intents_and_text_are_strictly_unapproved(self):
        from mfx_research.p381_remaining_entry_owner_review import _review_text_payload
        row = dict(review_intent="SUGGEST_DEFER", formula=None, units=None,
                   causal_asof_notes=None, rationale="Pending source review")
        self.assertEqual(_review_text_payload(row)[0], "SUGGEST_DEFER")
        for change in (dict(review_intent="APPROVED"), dict(review_intent=True),
                       dict(rationale="   "), dict(formula="x > y"),
                       dict(rationale="https://example.org"),
                       dict(rationale="x" * 513), dict(rationale="x\ny"),
                       dict(review_intent="PROPOSE_FORMULA")):
            with self.subTest(change=change), self.assertRaises(ValueError):
                _review_text_payload(dict(row, **change))
        formula = dict(row, review_intent="PROPOSE_FORMULA", formula="x > y",
                       units="dimensionless", causal_asof_notes="Closed bars only",
                       rationale=None)
        self.assertEqual(_review_text_payload(formula)[1:4],
                         ("x > y", "dimensionless", "Closed bars only"))

    def test_p386_evidence_reference_is_required_only_for_formula(self):
        from mfx_research.p381_remaining_entry_owner_review import _parse_entry_payload
        row = dict(review_intent="PROPOSE_FORMULA", formula="x > y",
                   units="dimensionless", causal_asof_notes="Closed bars only",
                   rationale=None, evidence_sha256="a" * 64)
        self.assertEqual(_parse_entry_payload(row).evidence_sha256, "a" * 64)
        for digest in (None, True, "A" * 64, "a" * 63, "g" * 64):
            with self.subTest(digest=digest), self.assertRaises(ValueError):
                _parse_entry_payload(dict(row, evidence_sha256=digest))
        suggestion = dict(review_intent="SUGGEST_REJECT", formula=None, units=None,
                          causal_asof_notes=None, rationale="Needs evidence",
                          evidence_sha256=None)
        self.assertIsNone(_parse_entry_payload(suggestion).evidence_sha256)
        with self.assertRaises(ValueError):
            _parse_entry_payload(dict(suggestion, evidence_sha256="a" * 64))

    @staticmethod
    def _proposal_for(slot, **updates):
        row = dict(label=slot.label, phase=slot.phase, source_scope=slot.source_scope,
                   source_paragraph_index=slot.source_paragraph_index,
                   source_context_sha256=slot.source_context_sha256,
                   review_intent="SUGGEST_DEFER", formula=None, units=None,
                   causal_asof_notes=None, evidence_sha256=None, rationale="Review pending")
        return dict(row, **updates)

    def test_p387_full_receipt_is_order_independent_and_never_approves(self):
        from mfx_research.p381_remaining_entry_owner_review import compile_entry_review_receipt
        slots = compile_entry_phase_inventory().slots
        template = compile_entry_review_template()
        empty = compile_entry_review_receipt(template)
        self.assertEqual((len(empty.rows), empty.proposals_count, empty.awaiting_proposal_slots),
                         (56, 0, 56))
        first = self._proposal_for(slots[0])
        last = self._proposal_for(slots[-1], review_intent="PROPOSE_FORMULA",
                                  formula="x > y", units="dimensionless",
                                  causal_asof_notes="Closed bars only", evidence_sha256="b" * 64)
        populated = compile_entry_review_receipt(dict(template, proposal_rows=[first, last]))
        self.assertEqual(populated, compile_entry_review_receipt(
            dict(template, proposal_rows=[last, first])))
        self.assertNotEqual(empty.receipt_sha256, populated.receipt_sha256)
        self.assertEqual((populated.proposals_count, populated.awaiting_proposal_slots), (2, 54))
        self.assertEqual(tuple(line.slot for line in populated.rows), slots)
        self.assertTrue(all(not line.source_numeric_approved for line in populated.rows))
        self.assertEqual((populated.approved_numeric_rules,
                          populated.original_b2s2_numeric_obligations_pending), (0, 36))
        self.assertFalse(populated.release_ready)
        self.assertEqual(populated.action, "NO_SIGNAL")

    def test_p388_rebuild_rejects_forged_types_authority_and_row_order(self):
        from mfx_research.p381_remaining_entry_owner_review import (
            compile_entry_review_receipt, verify_entry_review_receipt,
        )
        template = compile_entry_review_template()
        template["proposal_rows"] = [self._proposal_for(compile_entry_phase_inventory().slots[0])]
        receipt = compile_entry_review_receipt(template)
        self.assertEqual(verify_entry_review_receipt(receipt), receipt)
        first = receipt.rows[0]
        for bad in (replace(receipt, proposals_count=True),
                    replace(receipt, approved_numeric_rules=False),
                    replace(receipt, receipt_sha256="0" * 64),
                    replace(receipt, rows=tuple(reversed(receipt.rows))),
                    replace(receipt, rows=(replace(first, source_numeric_approved=True),)
                            + receipt.rows[1:]),
                    replace(receipt, rows=(replace(first, slot=replace(first.slot,
                                                source_context_sha256="0" * 64)),)
                            + receipt.rows[1:])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify_entry_review_receipt(bad)
        with self.assertRaises(TypeError):
            verify_entry_review_receipt(replace(receipt, rows=(replace(first, proposal={}),)
                                                + receipt.rows[1:]))

    def test_p389_summary_rebuilds_and_redacts_proposal_payloads(self):
        import json
        from mfx_research.p381_remaining_entry_owner_review import (
            compile_entry_review_receipt, summarize_entry_review,
        )
        slot = compile_entry_phase_inventory().slots[0]
        row = self._proposal_for(slot, review_intent="PROPOSE_FORMULA",
                                 formula="candidate_formula_marker", units="dimensionless",
                                 causal_asof_notes="Closed bars only", evidence_sha256="d" * 64)
        receipt = compile_entry_review_receipt(dict(compile_entry_review_template(),
                                                    proposal_rows=[row]))
        summary = summarize_entry_review(receipt)
        self.assertEqual((summary["formula_proposals"], summary["awaiting_proposal_slots"]), (1, 55))
        self.assertEqual(summary["approved_numeric_rules"], 0)
        self.assertEqual(summary["qualification"], "NOT_QUALIFIED")
        self.assertFalse(summary["may_publish"] or summary["may_trade"] or summary["release_ready"])
        encoded = json.dumps(summary)
        self.assertNotIn("candidate_formula_marker", encoded)
        self.assertNotIn("d" * 64, encoded)
        self.assertNotIn("Closed bars only", encoded)
        with self.assertRaises(ValueError):
            summarize_entry_review(replace(receipt, proposals_count=True))

    def test_p390_new_review_module_scope_and_h2_h3_manifest_pins_match(self):
        import json
        from hashlib import sha1
        from tools.mfx_h2_architecture_audit import ROOT, SCOPE, source_files
        scope = json.loads((ROOT / SCOPE).read_text(encoding="utf-8"))
        actual = sorted(path.relative_to(ROOT).as_posix()
                        for path in source_files(ROOT).values())
        self.assertEqual(scope["paths"], actual)
        self.assertIn("mfx_research/p381_remaining_entry_owner_review.py", actual)
        manifest = json.loads((ROOT / "docs/MFX_ALLOWED_BASELINE_DELTAS.json")
                              .read_text(encoding="utf-8"))
        pins = {entry["path"]: entry["expected_current_sha"]
                for entry in manifest["exceptions"] if "expected_current_sha" in entry}
        for path in (SCOPE, "docs/MFX_H3_MODULE_DISPOSITION_PROVISIONAL.md"):
            raw = (ROOT / path).read_bytes()
            digest = sha1(b"blob " + str(len(raw)).encode("ascii") + b"\x00" + raw).hexdigest()
            self.assertEqual(pins[path], digest)
