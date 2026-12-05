"""Focused invariants for the isolated full stream comparison."""
from types import ModuleType
import unittest
from unittest.mock import patch

from tools import mfx_ci_v2_canonical_full as full


class CanonicalFullTests(unittest.TestCase):
    def test_alias_discovery_identity_and_scope(self):
        a = ModuleType("mfx_research.a")
        b = ModuleType("test_b")
        c = ModuleType("unrelated")
        def original():
            return None
        a.fn = original
        b.other = original
        c.fn = original
        b.wrong = lambda: None
        got = full.aliases({"test_b": b, "unrelated": c, "mfx_research.a": a}, original)
        self.assertEqual(got, [(a, "fn"), (b, "other")])

    def test_alias_drift_rejected_before_receipt_validation(self):
        with patch.object(full.selective, "validate_receipts") as verify:
            with self.assertRaisesRegex(ValueError, "ALIAS_DRIFT"):
                full.validate("candidate", {}, {}, {}, {}, [], ["expected"], {"0": {"aliases": ["wrong"]}})
            verify.assert_not_called()

    def test_receipt_validator_preserves_exact_mode_and_plan(self):
        receipts = {"0": {"aliases": ["a"]}}
        with patch.object(full.selective, "validate_receipts", return_value={"ok": ["PASS", ""]}) as verify:
            self.assertEqual(full.validate("candidate", ["ok"], {}, {}, {"0": ["ok"]}, [1], ["a"], receipts),
                             {"ok": ["PASS", ""]})
            verify.assert_called_once_with("candidate", ["ok"], {}, {}, {"0": ["ok"]}, [1], receipts)
