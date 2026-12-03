"""Regression tests for descriptive cross-run SIM evidence comparisons."""
import unittest

from mfx_research import p777_sim_validation_transition as transition


class TestValidationTransition(unittest.TestCase):
    def test_p777_both_artifacts_require_independent_rebuild(self):
        from mfx_research.p767_sim_validation_artifact import run_validation_artifact
        from mfx_research.unified_modes import MfxMode
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        args = TestHoldoutComparison()._actual()
        payload = run_validation_artifact(MfxMode.VALIDATION, *args)
        left, right = transition._verified_pair(MfxMode.VALIDATION, payload, payload, args, args)
        self.assertEqual(left, right)
        for first, second in ((payload+b" ", payload), (payload, payload+b" ")):
            with self.assertRaises(ValueError):
                transition._verified_pair(MfxMode.VALIDATION, first, second, args, args)
        with self.assertRaises(ValueError):
            transition._verified_pair(MfxMode.VALIDATION, payload, payload, list(args), args)

    def test_p778_component_identity_changes_even_when_counts_equal(self):
        a = {"digests": {"evidence": "a", "comparison": "b"}, "key_count": 32}
        b = {"digests": {"evidence": "c", "comparison": "b"}, "key_count": 32}
        changes = transition._identity_changes(a, b)
        self.assertEqual(changes["evidence"], {"previous": "a", "current": "c", "changed": True})
        self.assertFalse(changes["comparison"]["changed"])

    def test_p779_support_changes_preserve_all_missing_categories_and_periods(self):
        a = {"ABSENT": 1, "EMPTY": 2, "MATCHED": 3, "UNRESOLVED_ONLY": 4}
        b = {"ABSENT": 0, "EMPTY": 3, "MATCHED": 4, "UNRESOLVED_ONLY": 3}
        result = transition._support_changes(
            {"development_support": a, "holdout_support": b},
            {"development_support": b, "holdout_support": a})
        self.assertEqual(result["development"]["ABSENT"]["delta"], -1)
        self.assertEqual(result["holdout"]["UNRESOLVED_ONLY"]["delta"], 1)
        self.assertEqual(set(result["development"]), set(a))
        with self.assertRaises(ValueError):
            transition._count_changes(a, {"MATCHED": 3})

    def test_p780_opportunity_changes_distinguish_unique_from_label_members(self):
        a = {"selected_members": 6, "unique_selected": 3}
        b = {"selected_members": 7, "unique_selected": 3}
        result = transition._opportunity_changes(
            {"development_opportunities": a, "holdout_opportunities": a},
            {"development_opportunities": b, "holdout_opportunities": a})
        self.assertEqual(result["development"]["selected_members"]["delta"], 1)
        self.assertEqual(result["development"]["unique_selected"]["delta"], 0)
        self.assertEqual(result["holdout"]["selected_members"]["delta"], 0)

    def test_p781_caveat_changes_keep_new_resolved_and_persistent_flags(self):
        a = {"support_caveats": {"A": 2, "B": 1}}
        b = {"support_caveats": {"A": 3, "C": 1}}
        result = transition._caveat_changes(a, b)
        self.assertEqual(result["A"]["status"], "PERSISTENT")
        self.assertEqual(result["A"]["delta"], 1)
        self.assertEqual(result["B"]["status"], "RESOLVED")
        self.assertEqual(result["C"]["status"], "NEW")

    def test_p782_support_rates_preserve_denominators_and_undefined(self):
        a = {"key_count": 0, "development_support": {"MATCHED": 0},
             "holdout_support": {"MATCHED": 0}}
        b = {"key_count": 32, "development_support": {"MATCHED": 2},
             "holdout_support": {"MATCHED": 0}}
        result = transition._support_rates(a, b)
        self.assertIsNone(result["development"]["previous"])
        self.assertEqual(result["development"]["current"], (2, 32))
        self.assertEqual(result["holdout"]["current"], (0, 32))
        with self.assertRaises(ValueError):
            transition._fraction(3, 2)
