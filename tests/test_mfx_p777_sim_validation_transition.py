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

    def test_p783_overlap_rates_use_unique_opportunity_denominator(self):
        a = {"unique_complete": 2, "unique_selected": 3, "multi_label_events": 1,
             "opposing_selected_events": 1, "largest_component": 2, "selected_members": 8}
        b = dict(a, unique_selected=0, unique_complete=0, multi_label_events=0,
                 opposing_selected_events=0, largest_component=0)
        result = transition._overlap_rates(
            {"development_opportunities": a, "holdout_opportunities": a},
            {"development_opportunities": b, "holdout_opportunities": a})
        self.assertEqual(result["development"]["previous"]["multi_label"], (1, 3))
        self.assertIsNone(result["development"]["current"]["completion"])
        self.assertEqual(result["holdout"]["current"]["largest_component"], (2, 3))

    def test_p784_real_comparison_same_artifact_keeps_no_signal_and_zero_deltas(self):
        from mfx_research.p767_sim_validation_artifact import run_validation_artifact
        from mfx_research.unified_modes import MfxMode
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        args = TestHoldoutComparison()._actual()
        payload = run_validation_artifact(MfxMode.VALIDATION, *args)
        report = transition.compare_validation_runs(MfxMode.VALIDATION, payload, payload, args, args)
        self.assertTrue(report["same_artifact"])
        self.assertEqual(report["action"], "NO_SIGNAL")
        self.assertFalse(report["parameter_selection_authorized"])
        self.assertFalse(report["market_oos_verified"])
        self.assertFalse(report["release_ready"])
        self.assertTrue(all(not x["changed"] for x in report["identities"].values()))
        self.assertTrue(all(row["delta"] == 0 for period in report["support_changes"].values()
                            for row in period.values()))

    def test_p785_transition_encoding_is_deterministic_bounded_and_exact(self):
        self.assertEqual(transition._encode_transition({"z": (1, 3), "a": None}),
                         b'{"a":null,"z":[1,3]}')
        with self.assertRaises(ValueError):
            transition._encode_transition({"x": "a"*32768})
        with self.assertRaises(ValueError):
            transition._encode_transition({"x": float("nan")})

    def test_p786_transition_verifier_rejects_forged_or_noncanonical_evidence(self):
        from mfx_research.p767_sim_validation_artifact import run_validation_artifact
        from mfx_research.unified_modes import MfxMode
        from test_mfx_p717_sim_holdout_comparison import TestHoldoutComparison
        evidence = TestHoldoutComparison()._actual()
        payload = run_validation_artifact(MfxMode.VALIDATION, *evidence)
        args = (MfxMode.VALIDATION, payload, payload, evidence, evidence)
        expected = transition.export_validation_transition(*args)
        self.assertEqual(transition.verify_validation_transition(expected, *args), expected)
        forged = expected.replace(b'"action":"NO_SIGNAL"', b'"action":"BUY"')
        self.assertNotEqual(forged, expected)
        with self.assertRaisesRegex(ValueError, "P786_EXACT"):
            transition.verify_validation_transition(forged, *args)
        for bad in (bytearray(expected), b""):
            with self.assertRaisesRegex(ValueError, "P786_BOUNDED"):
                transition.verify_validation_transition(bad, *args)
